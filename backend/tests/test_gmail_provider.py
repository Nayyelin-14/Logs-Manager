"""Gmail provider regression tests.

These tests exercise the Gmail notification code path without requiring
live Google credentials. They verify:

* ``send_gmail_email`` builds the correct raw RFC 2822 message and calls
  the ``users.messages.send`` endpoint (not ``messages.insert``).
* ``_refresh_gmail_access_token`` posts the correct grant fields to the
  OAuth token endpoint.
* ``send_email_notification`` dispatches to Gmail when ``EMAIL_PROVIDER=gmail``.
* Missing Gmail credentials return a clear failure instead of falling back
  to Resend.
* Invalid recipients/senders are rejected before any provider call.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.services.notifier import (
    GMAIL_API_URL,
    GMAIL_TOKEN_URL,
    send_email_notification,
    send_gmail_email,
)


@pytest.mark.asyncio
async def test_send_gmail_email_calls_messages_send_endpoint():
    """Gmail must use users.messages.send, never messages.insert."""
    captured = {}

    async def fake_post(url, **kwargs):
        captured["url"] = str(url)
        captured["json"] = kwargs.get("json")
        captured["headers"] = kwargs.get("headers")
        if "oauth2.googleapis.com/token" in str(url):
            return SimpleNamespace(
                is_success=True,
                status_code=200,
                json=lambda: {"access_token": "test-access-token"},
            )
        return SimpleNamespace(
            is_success=True,
            status_code=200,
            json=lambda: {"id": "gmail-msg-123"},
        )

    with patch("httpx.AsyncClient") as mock_client:
        mock_client.return_value.__aenter__.return_value.post = fake_post
        result = await send_gmail_email(
            recipient="recipient@example.com",
            subject="Test Alert",
            html_body="<p>hello</p>",
            text_body="hello",
            client_id="client-id",
            client_secret="client-secret",
            refresh_token="refresh-token",
            sender_email="sender@example.com",
        )

    assert result["status"] == "sent"
    assert result["message_id"] == "gmail-msg-123"
    assert "messages/send" in captured["url"]
    assert "insert" not in captured["url"]
    assert captured["json"] == {"raw": captured["json"]["raw"]}
    assert "Bearer" in captured["headers"]["Authorization"]


@pytest.mark.asyncio
async def test_send_gmail_email_rejects_missing_credentials():
    """Missing Gmail credentials must fail fast, never fall back to Resend."""
    result = await send_gmail_email(
        recipient="recipient@example.com",
        subject="Test",
        html_body="<p>hello</p>",
        client_id="",
        client_secret="",
        refresh_token="",
        sender_email="",
    )
    assert result["status"] == "failed"
    assert result["error"] == "missing_gmail_credentials"
    assert result["attempts"] == []


@pytest.mark.asyncio
async def test_send_gmail_email_rejects_invalid_recipient():
    result = await send_gmail_email(
        recipient="not-an-email",
        subject="Test",
        html_body="<p>hello</p>",
        client_id="cid",
        client_secret="csec",
        refresh_token="rtok",
        sender_email="sender@example.com",
    )
    assert result["status"] == "failed"
    assert result["error"] == "invalid_recipient"
    assert result["attempts"] == []


@pytest.mark.asyncio
async def test_send_email_notification_dispatches_to_gmail():
    """send_email_notification must route to Gmail when EMAIL_PROVIDER=gmail."""
    settings = SimpleNamespace(
        EMAIL_ENABLED=True,
        EMAIL_PROVIDER="gmail",
        GMAIL_CLIENT_ID="cid",
        GMAIL_CLIENT_SECRET="csec",
        GMAIL_REFRESH_TOKEN="rtok",
        GMAIL_SENDER_EMAIL="sender@example.com",
    )

    with patch("app.services.notifier.get_settings", return_value=settings), patch(
        "app.services.notifier.send_gmail_email",
        new=AsyncMock(return_value={"status": "sent", "message_id": "m-1"}),
    ) as mock_gmail:
        result = await send_email_notification(
            recipient="recipient@example.com",
            subject="Test",
            html_body="<p>hello</p>",
        )

    assert result["status"] == "sent"
    mock_gmail.assert_awaited_once()
    call_kwargs = mock_gmail.await_args.kwargs
    assert call_kwargs["client_id"] == "cid"
    assert call_kwargs["client_secret"] == "csec"
    assert call_kwargs["refresh_token"] == "rtok"
    assert call_kwargs["sender_email"] == "sender@example.com"


@pytest.mark.asyncio
async def test_send_email_notification_gmail_missing_creds_no_fallback():
    """Gmail with empty credentials must not silently fall back to Resend."""
    settings = SimpleNamespace(
        EMAIL_ENABLED=True,
        EMAIL_PROVIDER="gmail",
        GMAIL_CLIENT_ID="",
        GMAIL_CLIENT_SECRET="",
        GMAIL_REFRESH_TOKEN="",
        GMAIL_SENDER_EMAIL="sender@example.com",
    )

    with patch("app.services.notifier.get_settings", return_value=settings):
        result = await send_email_notification(
            recipient="recipient@example.com",
            subject="Test",
            html_body="<p>hello</p>",
        )

    assert result["status"] == "failed"
    assert result["error"] == "missing_gmail_credentials"
    assert result["attempts"] == []


@pytest.mark.asyncio
async def test_send_email_notification_email_disabled():
    settings = SimpleNamespace(EMAIL_ENABLED=False, EMAIL_PROVIDER="resend")
    with patch("app.services.notifier.get_settings", return_value=settings):
        result = await send_email_notification(
            recipient="recipient@example.com",
            subject="Test",
            html_body="<p>hello</p>",
        )
    assert result["status"] == "skipped"
    assert result["error"] == "email_disabled"


@pytest.mark.asyncio
async def test_send_gmail_email_uses_correct_token_endpoint():
    """Token refresh must hit the OAuth token endpoint, not Gmail API."""
    captured = {}

    async def fake_post(url, *, data=None, headers=None, timeout=None):
        captured["url"] = str(url)
        captured["data"] = data
        return SimpleNamespace(
            is_success=True,
            status_code=200,
            json=lambda: {"access_token": "new-access-token"},
        )

    with patch("httpx.AsyncClient") as mock_client:
        mock_client.return_value.__aenter__.return_value.post = fake_post
        from app.services.notifier import _refresh_gmail_access_token

        token = await _refresh_gmail_access_token(
            client_id="cid",
            client_secret="csec",
            refresh_token="rtok",
        )

    assert token == "new-access-token"
    assert captured["url"] == GMAIL_TOKEN_URL
    assert captured["data"]["grant_type"] == "refresh_token"
    assert captured["data"]["client_id"] == "cid"
    assert captured["data"]["client_secret"] == "csec"
    assert captured["data"]["refresh_token"] == "rtok"


@pytest.mark.asyncio
async def test_send_gmail_email_raw_message_structure():
    """The raw message must be a valid RFC 2822 message with To/From/Subject."""
    captured = {}

    async def fake_post(url, **kwargs):
        captured["json"] = kwargs.get("json")
        if "oauth2.googleapis.com/token" in str(url):
            return SimpleNamespace(
                is_success=True,
                status_code=200,
                json=lambda: {"access_token": "test-access-token"},
            )
        return SimpleNamespace(
            is_success=True,
            status_code=200,
            json=lambda: {"id": "msg-id"},
        )

    import base64

    with patch("httpx.AsyncClient") as mock_client:
        mock_client.return_value.__aenter__.return_value.post = fake_post
        await send_gmail_email(
            recipient="alice@example.com",
            subject="Critical Alert",
            html_body="<p>body</p>",
            text_body="body",
            client_id="cid",
            client_secret="csec",
            refresh_token="rtok",
            sender_email="logs@example.com",
        )

    raw = base64.urlsafe_b64decode(captured["json"]["raw"]).decode("utf-8")
    assert "To: alice@example.com" in raw
    assert "From: logs@example.com" in raw
    assert "Subject: Critical Alert" in raw
    assert "Content-Type: text/plain; charset=UTF-8" in raw
