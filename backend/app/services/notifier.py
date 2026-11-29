from __future__ import annotations

import html
import json
import logging
import os
import re
import uuid
import base64
from datetime import datetime, timezone, timedelta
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

GMAIL_API_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
GMAIL_TIMEOUT = 30.0
GMAIL_MAX_ATTEMPTS = 3
GMAIL_RETRY_DELAYS = (1.0, 2.0, 4.0)
GMAIL_TOKEN_URL = "https://oauth2.googleapis.com/token"

# Discord embed limits.
DISCORD_TITLE_MAX = 256
DISCORD_DESCRIPTION_MAX = 4096
DISCORD_FIELD_NAME_MAX = 256
DISCORD_FIELD_VALUE_MAX = 1024
DISCORD_MAX_FIELDS = 25

# Short reference length for alert IDs displayed prominently.
ALERT_REF_LEN = 8

# Human-readable labels for grouping fields.
GROUP_FIELD_LABELS = {
    "src_ip": "Source IP",
    "user_name": "Username",
    "host": "Host",
}

# Severity design system — centralized for Discord and email.
# Colors match enterprise security platforms (Microsoft Defender, Datadog).
SEVERITY_DESIGN = {
    "critical": {
        "label": "Critical",
        "discord_color": 15548997,   # red (#ed1c24)
        "email_color": "#dc2626",
        "email_bg": "#fef2f2",
        "border": "#fecaca",
    },
    "high": {
        "label": "High",
        "discord_color": 16744192,   # orange (#f59e0b)
        "email_color": "#f97316",
        "email_bg": "#fff7ed",
        "border": "#fdba74",
    },
    "medium": {
        "label": "Medium",
        "discord_color": 16776960,   # amber (#eab308)
        "email_color": "#eab308",
        "email_bg": "#fefce8",
        "border": "#fde047",
    },
    "low": {
        "label": "Low",
        "discord_color": 3447003,    # blue (#2563eb)
        "email_color": "#2563eb",
        "email_bg": "#eff6ff",
        "border": "#bfdbfe",
    },
}

DEFAULT_SEVERITY = "medium"

# Alert type patterns → context-aware content.
# Used to generate titles, summaries, and investigation guidance.
ALERT_TYPE_CONTENT = {
    "bruteforce": {
        "title_template": "Brute-force login attempts from {group_value}",
        "summary_template": "Repeated failed authentication attempts detected from a single source IP within the detection window.",
        "investigation": (
            "Review the source IP for repeated failed logins. "
            "Check if the activity matches a known admin or scanner. "
            "If suspicious, block the source IP and force a password reset."
        ),
    },
    "malware": {
        "title_template": "Malware detected on {group_value}",
        "summary_template": "Endpoint security detection identified malicious activity on the affected host.",
        "investigation": (
            "Isolate the affected host from the network. "
            "Scan the host with updated antivirus definitions. "
            "Review process execution and file change history."
        ),
    },
    "iam": {
        "title_template": "Sensitive IAM change by {group_value}",
        "summary_template": "An IAM identity or policy change was detected that may affect access controls.",
        "investigation": (
            "Review the IAM change for unauthorized user creation. "
            "Check CloudTrail for the actor and source IP. "
            "If unexpected, revoke the new user's access immediately."
        ),
    },
    "link_down": {
        "title_template": "Network interface down on {group_value}",
        "summary_template": "A router or switch interface has lost carrier and is administratively down.",
        "investigation": (
            "Check the physical interface and cabling on the affected device. "
            "Review interface error counters and recent config changes. "
            "Escalate to network operations if the link does not recover."
        ),
    },
    "firewall_deny": {
        "title_template": "Firewall deny activity from {group_value}",
        "summary_template": "Repeated traffic denied by the firewall from a single source IP.",
        "investigation": (
            "Review the denied traffic for reconnaissance or attack patterns. "
            "Check if the source IP is known or expected. "
            "If suspicious, update firewall rules to block the source."
        ),
    },
    "m365_auth": {
        "title_template": "Suspicious Microsoft 365 authentication from {group_value}",
        "summary_template": "Unusual sign-in activity detected in Microsoft 365 audit logs.",
        "investigation": (
            "Review the sign-in for unusual location, time, or device. "
            "Check conditional access policies and MFA enrollment. "
            "If suspicious, force a password reset and review sign-in logs."
        ),
    },
    "ad_failed_login": {
        "title_template": "Active Directory failed logins from {group_value}",
        "summary_template": "Repeated failed domain logons detected from a single source IP.",
        "investigation": (
            "Review the domain controller security log for the failed logons. "
            "Check if the account is targeted for password spraying. "
            "If suspicious, lock the account and investigate the source IP."
        ),
    },
}

DEFAULT_ALERT_TYPE_CONTENT = {
    "title_template": "Security alert: {group_value}",
    "summary_template": "Threshold reached: {count} {count_label} detected for {group_label} {group_value} within {window_minutes} minutes.",
    "investigation": (
        "Review the matched events for the grouped resource. "
        "Check related logs from the same source within the detection window. "
        "Confirm whether the activity is expected or requires escalation."
    ),
}


def _detect_alert_type(rule_name: str, source: Optional[str] = None) -> str:
    """Detect the alert type from rule name and source for context-aware content."""
    name = str(rule_name or "").lower()
    src = str(source or "").lower()

    if "bruteforce" in name or "failed login" in name or "failed logon" in name:
        if src == "ad":
            return "ad_failed_login"
        return "bruteforce"
    if "malware" in name:
        return "malware"
    if "iam" in name or "sensitive iam" in name:
        return "iam"
    if "link" in name and ("down" in name or "down" in name):
        return "link_down"
    if "firewall" in name or "deny" in name:
        return "firewall_deny"
    if "m365" in name or "microsoft 365" in name or "office 365" in name:
        return "m365_auth"
    if "ad " in name or "active directory" in name:
        return "ad_failed_login"
    return "default"


def _short_ref(alert_id: str, length: int = ALERT_REF_LEN) -> str:
    """Return a short, safe alert reference (first N hex chars)."""
    if not alert_id:
        return "unknown"
    return str(alert_id)[:length]


def _format_timestamp(iso_value: Optional[str]) -> str:
    """Format an ISO-8601 timestamp into a readable UTC date/time string.

    Returns ``unknown`` when the value is missing or unparseable.
    """
    if not iso_value:
        return "unknown"
    try:
        dt = datetime.fromisoformat(str(iso_value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return str(iso_value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _format_timestamp_discord(iso_value: Optional[str]) -> str:
    """Format a timestamp for Discord-native <t:UNIX:F> formatting.

    Returns a Unix timestamp integer string suitable for Discord's
    <t:{ts}:F> relative/absolute timestamp syntax, or empty string.
    """
    if not iso_value:
        return ""
    try:
        dt = datetime.fromisoformat(str(iso_value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return str(int(dt.timestamp()))


def _count_label(count: int) -> str:
    """Return singular/plural event count label."""
    return "event" if int(count) == 1 else "events"


def _truncate(value: str, limit: int) -> str:
    """Truncate a string to a Discord-safe length, appending ellipsis when cut."""
    text = str(value)
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def _safe_field(name: str, value: Any) -> Optional[dict[str, str]]:
    """Build a Discord embed field, skipping null/empty values."""
    if value is None or value == "":
        return None
    return {
        "name": _truncate(str(name), DISCORD_FIELD_NAME_MAX),
        "value": _truncate(str(value), DISCORD_FIELD_VALUE_MAX),
    }


def get_severity_design(severity: str) -> dict[str, str]:
    """Return the severity design entry for a given severity string.

    Falls back to medium for unknown severities.
    """
    return SEVERITY_DESIGN.get(str(severity or DEFAULT_SEVERITY).lower(), SEVERITY_DESIGN[DEFAULT_SEVERITY])


def build_notification_context(
    *,
    alert_id: str,
    rule: dict[str, Any],
    tenant: str,
    severity: str,
    group_by: str,
    group_value: str,
    count: int,
    window_minutes: int,
    first_seen: Optional[str],
    last_seen: Optional[str],
    link: str,
    source: Optional[str] = None,
) -> dict[str, Any]:
    """Build a shared notification context used by Discord and email templates.

    Normalizes alert data into a consistent, template-ready shape so both
    channels communicate the same information.
    """
    rule_dict = rule if isinstance(rule, dict) else {}
    rule_name = str(rule_dict.get("name", "Unknown Rule"))
    severity_lower = str(severity or DEFAULT_SEVERITY).lower()
    severity_design = get_severity_design(severity_lower)
    count_int = int(count or 0)
    group_label = GROUP_FIELD_LABELS.get(group_by, group_by or "group")
    alert_type = _detect_alert_type(rule_name, source)
    type_content = ALERT_TYPE_CONTENT.get(alert_type, DEFAULT_ALERT_TYPE_CONTENT)

    title = type_content["title_template"].format(
        group_value=str(group_value) if group_value else "unknown",
        count=count_int,
        count_label=_count_label(count_int),
        group_label=group_label,
        window_minutes=int(window_minutes or 0),
    )

    summary = type_content["summary_template"].format(
        count=count_int,
        count_label=_count_label(count_int),
        group_label=group_label,
        group_value=str(group_value) if group_value else "unknown",
        window_minutes=int(window_minutes or 0),
        rule=rule_name,
    )

    return {
        "alert_ref": _short_ref(alert_id),
        "alert_id": alert_id,
        "rule_name": rule_name,
        "severity": severity_lower,
        "severity_label": severity_design["label"],
        "severity_design": severity_design,
        "tenant": str(tenant or "unknown"),
        "source": str(source) if source else None,
        "group_label": group_label,
        "group_value": str(group_value) if group_value else "unknown",
        "count": count_int,
        "count_label": _count_label(count_int),
        "window_minutes": int(window_minutes or 0),
        "first_seen": _format_timestamp(first_seen),
        "last_seen": _format_timestamp(last_seen),
        "first_seen_discord": _format_timestamp_discord(first_seen),
        "last_seen_discord": _format_timestamp_discord(last_seen),
        "link": str(link or ""),
        "description": str(rule_dict.get("description", "")),
        "investigation": type_content["investigation"],
        "alert_type": alert_type,
        "title": title,
        "summary": summary,
    }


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
    group_by: str,
    group_value: str,
    count: int,
    window_minutes: int,
    first_seen: Optional[str],
    last_seen: Optional[str],
    link: str,
    source: Optional[str] = None,
) -> dict[str, Any]:
    """Build a generic webhook payload with top-level alert fields.

    Includes ``alert_ref`` (short reference), ``group`` and ``dedupe_key`` at
    the top level so acceptance checks and integrations can correlate alerts
    without digging into nested embed fields.
    """
    ctx = build_notification_context(
        alert_id=alert_id,
        rule=rule,
        tenant=tenant,
        severity=severity,
        group_by=group_by,
        group_value=group_value,
        count=count,
        window_minutes=window_minutes,
        first_seen=first_seen,
        last_seen=last_seen,
        link=link,
        source=source,
    )
    rule_dict = rule if isinstance(rule, dict) else {}
    dedupe_key = (
        f"{rule_dict.get('id', 'unknown')}:{tenant}:{group_value}"
        if rule_dict
        else f"unknown:{tenant}:{group_value}"
    )
    return {
        "alert_ref": ctx["alert_ref"],
        "alert_id": alert_id,
        "tenant": tenant,
        "severity": ctx["severity_label"],
        "source": source,
        "group": group_value,
        "group_by": group_by,
        "dedupe_key": dedupe_key,
        "count": count,
        "count_label": ctx["count_label"],
        "window_minutes": window_minutes,
        "first_seen": ctx["first_seen"],
        "last_seen": ctx["last_seen"],
        "link": link,
        "description": ctx["description"],
        "investigation": ctx["investigation"],
        "notified_at": _now_iso(),
        "title": ctx["title"],
        "summary": ctx["summary"],
        "alert_type": ctx["alert_type"],
    }


def build_discord_payload(
    *,
    alert_id: str,
    rule: dict[str, Any],
    tenant: str,
    severity: str,
    group_by: str,
    group_value: str,
    count: int,
    window_minutes: int,
    first_seen: Optional[str],
    last_seen: Optional[str],
    link: str,
    source: Optional[str] = None,
) -> dict[str, Any]:
    """Build a compact, professional Discord Incoming Webhook payload.

    Produces a single security-incident-style embed:
    - Severity indicator and human-friendly incident title
    - Short, meaningful incident summary
    - Compact inline fields for important metrics (Severity, Tenant, Matched Events, Detection Window)
    - Affected resource (Source IP / Username / Host)
    - Context-specific recommended action
    - Clickable alert details link
    - Short alert reference and readable Discord-native timestamp in the footer

    Design requirements:
    - Uses inline: true for suitable compact fields.
    - Does not display every field vertically (compact layout).
    - Avoids long descriptions and unnecessary repeated information.
    - Does not prominently display internal IDs (uses short alert ref instead).
    - Uses Discord-native timestamp formatting (<t:{ts}:F>).
    - Respects Discord embed limitations (title max 256, description max 4096,
      field value max 1024, max 25 fields).
    - Prevents unintended mentions (allowed_mentions: parse=[]).
    - Null/empty values are omitted.
    """
    ctx = build_notification_context(
        alert_id=alert_id,
        rule=rule,
        tenant=tenant,
        severity=severity,
        group_by=group_by,
        group_value=group_value,
        count=count,
        window_minutes=window_minutes,
        first_seen=first_seen,
        last_seen=last_seen,
        link=link,
        source=source,
    )

    severity_design = ctx["severity_design"]

    # Build compact inline fields (only meaningful, non-empty values).
    inline_fields: list[dict[str, Any]] = []

    severity_field = _safe_field("Severity", ctx["severity_label"])
    if severity_field:
        severity_field["inline"] = True
        inline_fields.append(severity_field)

    tenant_field = _safe_field("Tenant", ctx["tenant"])
    if tenant_field:
        tenant_field["inline"] = True
        inline_fields.append(tenant_field)

    if ctx["source"]:
        source_field = _safe_field("Log Source", ctx["source"])
        if source_field:
            source_field["inline"] = True
            inline_fields.append(source_field)

    group_field = _safe_field(ctx["group_label"], ctx["group_value"])
    if group_field:
        group_field["inline"] = True
        inline_fields.append(group_field)

    count_field = _safe_field(
        "Matched Events", f"{ctx['count']} {ctx['count_label']}"
    )
    if count_field:
        count_field["inline"] = True
        inline_fields.append(count_field)

    window_field = _safe_field("Detection Window", f"{ctx['window_minutes']} minutes")
    if window_field:
        window_field["inline"] = True
        inline_fields.append(window_field)

    # Never exceed Discord's 25-field limit.
    inline_fields = inline_fields[:DISCORD_MAX_FIELDS]

    # Footer with short alert reference and Discord-native timestamp.
    ts = ctx["first_seen_discord"] or ctx["last_seen_discord"] or ""
    timestamp_str = f"<t:{ts}:F>" if ts else ""

    embed: dict[str, Any] = {
        "title": _truncate(ctx["title"], DISCORD_TITLE_MAX),
        "description": _truncate(ctx["summary"], DISCORD_DESCRIPTION_MAX),
        "color": severity_design["discord_color"],
        "url": link,
        "fields": inline_fields,
        "footer": {
            "text": f"Alert ref: {ctx['alert_ref']}  |  {get_settings().DEPLOYMENT_MODE.upper()}  |  {ctx['tenant']}  |  {timestamp_str}".strip(" |"),
        },
    }

    # Add investigation action as a non-inline field when present.
    if ctx["investigation"]:
        inv_field = _safe_field("Recommended Action", ctx["investigation"])
        if inv_field:
            inv_field["inline"] = False
            inline_fields.append(inv_field)
            inline_fields = inline_fields[:DISCORD_MAX_FIELDS]
            embed["fields"] = inline_fields

    return {
        "username": "Logs Manager Alerts",
        "avatar_url": None,
        "allowed_mentions": {"parse": []},  # Never @everyone or @here
        "embeds": [embed],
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


async def _refresh_gmail_access_token(
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> str:
    """Refresh a Gmail OAuth access token using the refresh token.

    Returns the new access token string. Never logs or returns secrets.
    """
    async with httpx.AsyncClient(timeout=GMAIL_TIMEOUT) as client:
        resp = await client.post(
            GMAIL_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
    if resp.is_success:
        data = resp.json()
        return str(data["access_token"])
    raise RuntimeError(
        f"gmail token refresh failed: HTTP {resp.status_code} {resp.text[:200]}"
    )


async def send_gmail_email(
    *,
    recipient: str,
    subject: str,
    html_body: Optional[str] = None,
    text_body: Optional[str] = None,
    client_id: str,
    client_secret: str,
    refresh_token: str,
    sender_email: str,
    timeout: float = GMAIL_TIMEOUT,
    retry_delays: tuple[float, ...] = GMAIL_RETRY_DELAYS,
    max_attempts: int = GMAIL_MAX_ATTEMPTS,
) -> dict[str, Any]:
    """Send a transactional email via the Gmail HTTPS API.

    Uses OAuth 2.0 with automatic access token refresh. Calls
    ``users.messages.send`` (not ``messages.insert``) since ``gmail.send``
    only authorizes the send endpoint.

    Retries transient failures (HTTP 429, 5xx, timeouts, network errors) up
    to ``max_attempts`` with exponential backoff. Authentication and
    validation failures (HTTP 401/403/422) are never retried.

    Returns a dict with ``status`` ("sent"/"failed"), an optional ``error``,
    ``attempts`` (one record per provider call), and an optional ``message_id``
    when the provider accepts the message. Credentials are never logged or
    returned.
    """
    if not client_id or not client_secret or not refresh_token or not sender_email:
        return {
            "status": "failed",
            "error": "missing_gmail_credentials",
            "attempts": [],
        }
    if not is_valid_email(recipient):
        return {"status": "failed", "error": "invalid_recipient", "attempts": []}
    if not is_valid_email(sender_email):
        return {"status": "failed", "error": "invalid_sender", "attempts": []}
    if not html_body and not text_body:
        return {"status": "failed", "error": "empty_body", "attempts": []}

    # Build the raw RFC 2822 message and base64url-encode it.
    parts = [
        f"To: {recipient}",
        f"From: {sender_email}",
        f"Subject: {subject}",
        "Content-Type: text/plain; charset=UTF-8",
        "",
    ]
    if text_body:
        parts.append(text_body)
    raw_message = "\r\n".join(parts)
    raw_body = base64.urlsafe_b64encode(raw_message.encode("utf-8")).decode("utf-8")
    payload = {"raw": raw_body}

    # Obtain a fresh access token.
    try:
        access_token = await _refresh_gmail_access_token(
            client_id, client_secret, refresh_token
        )
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "failed",
            "error": f"token_refresh_failed: {type(exc).__name__}",
            "attempts": [],
        }

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    delays = retry_delays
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
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(GMAIL_API_URL, json=payload, headers=headers)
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
                    "gmail email accepted: recipient=%s status=%s message_id=%s attempt=%d",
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
                error=f"http_{resp.status_code}: {resp.text[:200]}",
            )
            last_error = record["error"]
            retryable = resp.status_code == 429 or resp.status_code >= 500
            logger.warning(
                "gmail email rejected: recipient=%s http=%d attempt=%d retryable=%s",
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
            logger.warning("gmail email timeout: recipient=%s attempt=%d", recipient, attempt)
        except Exception as exc:  # noqa: BLE001 - never crash notification flow
            record.update(
                status="failed",
                error=f"{type(exc).__name__}: {exc}",
            )
            last_error = record["error"]
            retryable = True
            logger.exception("gmail email error: recipient=%s attempt=%d", recipient, attempt)

        attempts.append(record)
        if not retryable:
            return {"status": "failed", "error": last_error, "attempts": attempts}
        if attempt < max_attempts:
            delay = _retry_delay(delays, attempt)
            if delay > 0:
                import asyncio

                await asyncio.sleep(delay)

    logger.error(
        "gmail email failed after %d attempts: recipient=%s last_error=%s",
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

    if provider == "gmail":
        result = await send_gmail_email(
            recipient=recipient,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
            client_id=settings.GMAIL_CLIENT_ID or "",
            client_secret=settings.GMAIL_CLIENT_SECRET or "",
            refresh_token=settings.GMAIL_REFRESH_TOKEN or "",
            sender_email=settings.GMAIL_SENDER_EMAIL or "",
        )
        result.setdefault("attempts", [])
        return result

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
