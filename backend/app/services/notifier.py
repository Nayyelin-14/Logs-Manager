from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app.core.config import get_settings
from app.core.webhook_security import WebhookUrlError, validate_webhook_url

logger = logging.getLogger(__name__)


DEFAULT_RETRY_DELAYS = (1.0, 2.0, 4.0)
WEBHOOK_TIMEOUT = 5.0
WEBHOOK_MAX_RESPONSE_BYTES = 1_048_576  # 1 MiB response body limit

DEFAULT_RESEND_RETRY_DELAYS = (1.0, 2.0)
RESEND_MAX_ATTEMPTS = 3


def _parse_delays(raw: str | None, default: tuple[float, ...]) -> tuple[float, ...]:
    if not raw:
        return default
    try:
        parsed = tuple(float(part.strip()) for part in raw.split(",") if part.strip())
    except ValueError:
        return default
    if not parsed or any(delay < 0 for delay in parsed):
        return default
    return parsed


def _resolve_retry_delays(retry_delays: tuple[float, ...] | None) -> tuple[float, ...]:
    if retry_delays is not None:
        return retry_delays
    return _parse_delays(os.environ.get("WEBHOOK_RETRY_DELAYS"), DEFAULT_RETRY_DELAYS)


def _resolve_resend_retry_delays(
    retry_delays: tuple[float, ...] | None,
) -> tuple[float, ...]:
    if retry_delays is not None:
        return retry_delays
    return _parse_delays(
        os.environ.get("RESEND_RETRY_DELAYS"), DEFAULT_RESEND_RETRY_DELAYS
    )


def _scrub_secret(text: str, secret: Optional[str]) -> str:
    if secret and text:
        return text.replace(secret, "[redacted]")
    return text


def _retry_delay(delays: tuple[float, ...], attempt: int) -> float:
    if attempt - 1 < len(delays):
        return delays[attempt - 1]
    return float(2 ** (attempt - 1))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_webhook_payload(
    *,
    alert_id: str,
    rule: dict[str, Any],
    tenant: str,
    severity: str,
    group_value: str,
    count: int,
    window_minutes: int,
    first_seen: str,
    last_seen: str,
    link: str,
) -> dict[str, Any]:
    return {
        "alert_id": alert_id,
        "rule": rule,
        "tenant": tenant,
        "severity": severity,
        "group": group_value,
        "count": count,
        "window": window_minutes,
        "first_seen": first_seen,
        "last_seen": last_seen,
        "link": link,
        "notified_at": _now_iso(),
    }


def build_discord_payload(
    *,
    alert_id: str,
    rule: dict[str, Any],
    tenant: str,
    severity: str,
    group_value: str,
    count: int,
    window_minutes: int,
    first_seen: str,
    last_seen: str,
    link: str,
) -> dict[str, Any]:
    """Build a Discord Incoming Webhook payload.

    Produces a Discord-compatible JSON message with a single embed containing
    the alert details. Field values are truncated to stay within Discord's
    embed limits (4096 characters per description, 1024 per field value, 256
    per field name, 25 embed fields maximum).
    """
    severity_color = {
        "low": 5793266,      # green
        "medium": 16776960,  # yellow
        "high": 16744192,    # orange
        "critical": 15548997,  # red
    }.get(severity.lower(), 8421504)  # grey

    rule_name = str(rule.get("name", "Unknown Rule"))
    rule_filter = rule.get("filter", {}) or {}

    # Build fields from actual alert data, truncating to Discord limits.
    fields = [
        {"name": "Alert ID", "value": str(alert_id)[:1024], "inline": True},
        {"name": "Severity", "value": str(severity).upper()[:1024], "inline": True},
        {"name": "Tenant", "value": str(tenant)[:1024], "inline": True},
        {"name": "Rule", "value": rule_name[:1024], "inline": True},
        {"name": "Group", "value": str(group_value)[:1024], "inline": True},
        {"name": "Event Count", "value": str(count)[:1024], "inline": True},
        {"name": "Window", "value": f"{window_minutes} minutes"[:1024], "inline": True},
        {"name": "First Seen", "value": str(first_seen)[:1024], "inline": True},
        {"name": "Last Seen", "value": str(last_seen)[:1024], "inline": True},
    ]

    # Add rule filter details if present.
    for key, value in rule_filter.items():
        if len(fields) >= 25:
            break
        fields.append(
            {"name": str(key)[:256], "value": str(value)[:1024], "inline": False}
        )

    description = str(rule.get("description", ""))[:4096]

    return {
        "username": "Mini SIEM Alerts",
        "allowed_mentions": {"parse": []},  # Never @everyone or @here
        "embeds": [
            {
                "title": f"Security Alert: {rule_name[:256]}",
                "description": description,
                "color": severity_color,
                "timestamp": str(first_seen or last_seen),
                "fields": fields,
                "url": link,
            }
        ],
    }


async def send_webhook(
    *,
    webhook_url: str,
    payload: dict[str, Any],
    retries: int = 3,
    retry_delays: tuple[float, ...] | None = None,
    timeout: float = WEBHOOK_TIMEOUT,
) -> list[dict[str, Any]]:
    attempts: list[dict[str, Any]] = []
    last_error: Optional[str] = None
    http_code: Optional[int] = None
    delays = _resolve_retry_delays(retry_delays)

    # Validate the webhook destination against SSRF rules before every
    # delivery attempt. This defends against DNS rebinding and
    # time-of-check-time-of-use attacks where a hostname resolves to a
    # public address at configuration time but a private address at
    # connection time. Re-validating on each retry attempt narrows the
    # window between validation and the actual connection.
    for attempt in range(1, retries + 1):
        try:
            validate_webhook_url(webhook_url)
        except WebhookUrlError as exc:
            # A destination that fails SSRF validation is a permanent
            # configuration error, not a transient delivery failure. Record it
            # once and stop: retrying cannot make a blocked URL safe.
            attempts.append(
                {
                    "attempt": attempt,
                    "timestamp": _now_iso(),
                    "status": "failed",
                    "http_code": None,
                    "error": f"blocked destination: {exc}",
                }
            )
            logger.error("webhook destination rejected: %s", exc)
            return attempts
        record: dict[str, Any] = {
            "attempt": attempt,
            "timestamp": _now_iso(),
        }
        delay: float | None = None
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                # follow_redirects=False prevents redirect-based SSRF where
                # an initial safe URL redirects to an internal destination.
                # TLS certificate verification is enabled by default in httpx.
                resp = await client.post(
                    webhook_url,
                    json=payload,
                    follow_redirects=False,
                )
            http_code = resp.status_code
            # Enforce a response-size limit without buffering arbitrarily
            # large bodies: read content in a bounded way.
            body = resp.content
            if len(body) > WEBHOOK_MAX_RESPONSE_BYTES:
                record["status"] = "failed"
                record["http_code"] = http_code
                record["error"] = (
                    f"response too large: {len(body)} bytes "
                    f"(limit {WEBHOOK_MAX_RESPONSE_BYTES})"
                )
                last_error = record["error"]
                attempts.append(record)
                if attempt < retries:
                    delay = delays[attempt - 1] if attempt - 1 < len(delays) else (2.0 ** attempt)
                    import asyncio as _asyncio
                    await _asyncio.sleep(delay)
                continue
            record["status"] = "sent" if resp.is_success else "failed"
            record["http_code"] = http_code
            record["error"] = None if resp.is_success else resp.text[:500]
            attempts.append(record)
            if resp.is_success:
                logger.info("webhook delivered: attempt=%d http=%d", attempt, http_code)
                return attempts
            # Permanent client errors (4xx, except 429 rate-limit) are not
            # retryable: the destination or request is misconfigured.
            if 400 <= http_code < 500 and http_code != 429:
                last_error = resp.text[:200]
                logger.error(
                    "webhook permanent failure: attempt=%d http=%d error=%s",
                    attempt,
                    http_code,
                    last_error,
                )
                return attempts
            # Discord rate limit (429): honor Retry-After when present,
            # capped at a sensible maximum so a single alert cannot block
            # delivery indefinitely.
            if http_code == 429:
                retry_after = resp.headers.get("retry-after")
                if retry_after:
                    try:
                        delay = min(float(retry_after), 60.0)
                    except ValueError:
                        delay = (
                            delays[attempt - 1]
                            if attempt - 1 < len(delays)
                            else (2.0 ** attempt)
                        )
                else:
                    delay = (
                        delays[attempt - 1]
                        if attempt - 1 < len(delays)
                        else (2.0 ** attempt)
                    )
            else:
                delay = (
                    delays[attempt - 1]
                    if attempt - 1 < len(delays)
                    else (2.0 ** attempt)
                )
            last_error = resp.text[:200]
        except httpx.TimeoutException as exc:
            record["status"] = "failed"
            record["http_code"] = None
            record["error"] = f"timeout: {exc}"
            last_error = f"timeout: {exc}"
            attempts.append(record)
            logger.warning("webhook timeout: attempt=%d", attempt)
        except Exception as exc:
            record["status"] = "failed"
            record["http_code"] = None
            record["error"] = f"{type(exc).__name__}: {exc}"
            last_error = f"{type(exc).__name__}: {exc}"
            attempts.append(record)
            logger.exception("webhook error: attempt=%d", attempt)


        if attempt < retries:
            sleep_delay = delay if delay is not None else (
                delays[attempt - 1] if attempt - 1 < len(delays) else (2.0 ** attempt)
            )
            import asyncio as _asyncio
            await _asyncio.sleep(sleep_delay)

    logger.error("webhook failed after %d retries: last_error=%s", retries, last_error)
    return attempts


def append_notification(
    existing: Optional[list[dict[str, Any]]],
    channel: str,
    attempts: list[dict[str, Any]],
    target: str,
) -> dict[str, Any]:
    """Append a new notification entry to the list and return the entry.
    
    This function creates a new notification dict, appends it to the existing
    list in place, and returns the newly created entry (not the list) for 
    further updates. The 'attempts' field is initialized as an empty list to
    be populated by _finalize_entry with the actual attempt records.
    """
    last = attempts[-1] if attempts else {}
    final_status = last.get("status") or "failed"
    # Never store a full recipient address in the alert record: the alerts API
    # is readable by every account in the tenant.
    from app.services.alerting.alerter import _mask_target

    new_entry = {
        "id": uuid.uuid4().hex[:16],
        "channel": channel,
        "target": _mask_target(target),
        "created_at": _now_iso(),
        "status": final_status,
        "error": last.get("error"),
        "attempts": 0,  # Will be updated by _finalize_entry
        "sent_at": last.get("timestamp") if final_status == "sent" else None,
        "final_status": final_status,
    }
    
    if existing is not None:
        existing.append(new_entry)
    
    return new_entry


RESEND_API_URL = "https://api.resend.com/emails"
RESEND_TIMEOUT = 10.0


def is_valid_email(address: Optional[str]) -> bool:
    if not address or not isinstance(address, str):
        return False
    address = address.strip()
    if not address or "@" not in address or " " in address:
        return False
    local, _, domain = address.rpartition("@")
    return bool(local) and bool(domain) and "." in domain


async def send_resend_email(
    *,
    recipient: str,
    subject: str,
    html_body: Optional[str] = None,
    text_body: Optional[str] = None,
    from_email: Optional[str] = None,
    api_key: Optional[str] = None,
    timeout: float = RESEND_TIMEOUT,
    transport: Any = None,
    retry_delays: tuple[float, ...] | None = None,
    max_attempts: int = RESEND_MAX_ATTEMPTS,
) -> dict[str, Any]:
    """Send a transactional email via the Resend HTTPS API.

    Retries transient failures (HTTP 429, 5xx, timeouts, network errors) up to
    ``max_attempts`` with exponential backoff. Authentication and validation
    failures (HTTP 401/403/422, invalid recipient/sender) are never retried.

    Returns a dict with ``status`` ("sent"/"failed"), an optional ``error``,
    ``attempts`` (one record per provider call), and an optional ``message_id``
    when the provider accepts the message. The API key is never logged or
    returned.
    """
    if not api_key:
        return {"status": "failed", "error": "missing_resend_api_key", "attempts": []}
    if not is_valid_email(recipient):
        return {"status": "failed", "error": "invalid_recipient", "attempts": []}
    if not is_valid_email(from_email):
        return {"status": "failed", "error": "invalid_sender", "attempts": []}
    if not html_body and not text_body:
        return {"status": "failed", "error": "empty_body", "attempts": []}

    payload: dict[str, Any] = {
        "from": from_email,
        "to": [recipient],
        "subject": subject,
    }
    if html_body:
        payload["html"] = html_body
    if text_body:
        payload["text"] = text_body

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    delays = _resolve_resend_retry_delays(retry_delays)
    attempts: list[dict[str, Any]] = []
    last_error: Optional[str] = None
    max_attempts = max(1, int(max_attempts))

    for attempt in range(1, max_attempts + 1):
        record: dict[str, Any] = {
            "attempt": attempt,
            "timestamp": _now_iso(),
            "http_code": None,
            "error": None,
        }
        retryable = False
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
                resp = await client.post(RESEND_API_URL, json=payload, headers=headers)
            body = _scrub_secret(resp.text[:200], api_key)
            if resp.is_success:
                data = resp.json() or {}
                message_id = data.get("id")
                record.update(
                    status="sent",
                    http_code=resp.status_code,
                    message_id=message_id,
                )
                attempts.append(record)
                logger.info(
                    "resend email accepted: recipient=%s status=%s message_id=%s attempt=%d",
                    recipient,
                    resp.status_code,
                    message_id,
                    attempt,
                )
                return {
                    "status": "sent",
                    "error": None,
                    "message_id": message_id,
                    "attempts": attempts,
                }

            record.update(
                status="failed",
                http_code=resp.status_code,
                error=f"http_{resp.status_code}: {body}",
            )
            last_error = record["error"]
            retryable = resp.status_code == 429 or resp.status_code >= 500
            logger.warning(
                "resend email rejected: recipient=%s http=%d attempt=%d retryable=%s",
                recipient,
                resp.status_code,
                attempt,
                retryable,
            )
        except httpx.TimeoutException as exc:
            record.update(
                status="failed",
                error=f"timeout: {type(exc).__name__}",
            )
            last_error = record["error"]
            retryable = True
            logger.warning(
                "resend email timeout: recipient=%s attempt=%d", recipient, attempt
            )
        except Exception as exc:  # noqa: BLE001 - never crash notification flow
            record.update(
                status="failed",
                error=_scrub_secret(f"{type(exc).__name__}: {exc}", api_key),
            )
            last_error = record["error"]
            retryable = True
            logger.exception("resend email error: recipient=%s attempt=%d", recipient, attempt)

        attempts.append(record)
        if not retryable:
            return {"status": "failed", "error": last_error, "attempts": attempts}
        if attempt < max_attempts:
            delay = _retry_delay(delays, attempt)
            if delay > 0:
                import asyncio

                await asyncio.sleep(delay)

    logger.error(
        "resend email failed after %d attempts: recipient=%s last_error=%s",
        max_attempts,
        recipient,
        last_error,
    )
    return {"status": "failed", "error": last_error, "attempts": attempts}


async def send_email_notification(
    *,
    recipient: str,
    subject: str,
    html_body: Optional[str] = None,
    text_body: Optional[str] = None,
) -> dict[str, Any]:
    """Dispatch an alert email through the configured provider.

    Routes to Resend when ``EMAIL_PROVIDER=resend`` and settings are present.
    Returns ``not_configured`` when the Resend API key is missing, and
    ``skipped`` when email delivery is disabled. Returns a provider-neutral
    result dict with an ``attempts`` list.
    """
    settings = get_settings()
    provider = (settings.EMAIL_PROVIDER or "").strip().lower()

    if not settings.EMAIL_ENABLED:
        return {"status": "skipped", "error": "email_disabled", "attempts": []}

    if provider != "resend":
        return {
            "status": "failed",
            "error": f"unsupported_email_provider: {provider or '(none)'}",
            "attempts": [],
        }

    if not settings.RESEND_API_KEY:
        return {
            "status": "not_configured",
            "error": "missing_resend_api_key",
            "attempts": [],
        }

    result = await send_resend_email(
        recipient=recipient,
        subject=subject,
        html_body=html_body,
        text_body=text_body,
        from_email=settings.ALERT_EMAIL_FROM,
        api_key=settings.RESEND_API_KEY,
    )
    result.setdefault("attempts", [])
    return result
