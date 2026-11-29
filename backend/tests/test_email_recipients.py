"""Recipient precedence for alert emails.

The delivery contract is rule targets -> tenant alert list -> rule creator.
These tests pin the pure resolver so a future refactor cannot silently spray a
whole tenant list or skip the creator fallback.
"""

from __future__ import annotations

from app.services.alerting.alerter import resolve_email_recipients


def test_rule_emails_win_over_tenant_and_creator():
    recipients = resolve_email_recipients(
        {"emails": ["  SOC@Example.com ", "soc@example.com", "oncall@example.com"]},
        ["tenant@example.com"],
        "creator@example.com",
    )
    # Case-insensitive de-duplication preserves the first spelling.
    assert recipients == ["SOC@Example.com", "oncall@example.com"]


def test_comma_string_and_single_email_keys_are_accepted():
    assert resolve_email_recipients(
        {"emails": "a@example.com, b@example.com"},
        [],
        None,
    ) == ["a@example.com", "b@example.com"]
    assert resolve_email_recipients(
        {"email": "single@example.com"},
        [],
        None,
    ) == ["single@example.com"]


def test_tenant_list_is_used_when_the_rule_has_no_targets():
    recipients = resolve_email_recipients(
        {"cooldown_minutes": 15},
        ["tenant@example.com"],
        "creator@example.com",
    )
    assert recipients == ["tenant@example.com"]


def test_creator_is_the_last_fallback():
    assert resolve_email_recipients({}, [], "creator@example.com") == [
        "creator@example.com"
    ]
    assert resolve_email_recipients(None, None, None) == []
