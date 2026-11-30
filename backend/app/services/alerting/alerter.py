from __future__ import annotations

import hashlib
import html
import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import (
    Alert,
    AlertRule,
    AlertStatus,
    EmailNotification,
    EmailStatus,
    EmailType,
)
from app.core.config import get_settings
from app.models.tenant import Tenant
from app.services.email_templates import (
    build_alert_email_html,
    build_alert_email_text,
    build_not_configured_email_html,
    build_not_configured_email_text,
)
from app.services.notifier import (
    build_discord_payload,
    build_webhook_payload,
    is_valid_email,
    send_email_notification,
    send_webhook,
    append_notification,
)

logger = logging.getLogger(__name__)

# Per-channel delivery status constants.
STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing"
STATUS_SENT = "sent"
STATUS_FAILED = "failed"
STATUS_RETRYING = "retrying"
STATUS_NOT_CONFIGURED = "not_configured"
STATUS_SKIPPED = "skipped"

# Maximum delivery attempts per channel before giving up on auto-retry.
MAX_DELIVERY_ATTEMPTS = 5

# Maximum age (hours) for a notification to remain retryable.
MAX_NOTIFICATION_AGE_HOURS = 168

# Lease duration (seconds) for claiming a notification during recovery.
PROCESSING_LEASE_SECONDS = 300


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_alert_link(alert_id: str) -> str:
    """Absolute deep link to an alert in the web UI.

    Discord rejects relative embed URLs (``{"embeds":["0"]}``) and email
    clients need a clickable absolute URL, so notifications must never carry a
    bare ``/alerts/<id>`` path.

    The frontend AlertsPage supports ``?alertId=<id>`` to open a specific
    alert's detail panel directly. The base URL comes from
    ``PUBLIC_APP_URL`` which is environment-specific:
    - Native localhost: ``http://localhost:5173``
    - Docker Appliance: ``https://localhost:8443`` (via PUBLIC_APP_URL env)
    - SaaS: ``https://logs-manager.vercel.app`` (via Render env vars)
    """
    base = (get_settings().PUBLIC_APP_URL or "").strip().rstrip("/")
    path = f"/alerts?alertId={alert_id}"
    return f"{base}{path}" if base else path


def _next_retry_iso(attempts: int) -> str:
    """Compute the next retry time using bounded exponential backoff."""
    delay_minutes = min(60, 1 * (5 ** (attempts - 1)))
    return (datetime.now(timezone.utc) + timedelta(minutes=delay_minutes)).isoformat()


def _email_notification_id(alert_id: str, recipient: str) -> str:
    """Generate a unique ID for an email notification.
    
    Uses the alert ID and recipient email to create a deterministic
    notification ID for upsert operations.
    """
    import hashlib
    # Create a deterministic hash from alert_id + recipient
    combined = f"{alert_id}:{recipient}".encode()
    return hashlib.sha256(combined).hexdigest()[:150]


def _new_channel_entry(
    *,
    channel: str,
    target: Optional[str],
    status: str = STATUS_PENDING,
    max_attempts: int = MAX_DELIVERY_ATTEMPTS,
) -> dict[str, Any]:
    """Create a new per-channel delivery entry."""
    return {
        "id": uuid.uuid4().hex[:16],
        "channel": channel,
        "target": _mask_target(target),
        "status": status,
        "attempts": 0,
        "max_attempts": max_attempts,
        "last_error": None,
        "last_attempt_at": None,
        "next_retry_at": _now_iso() if status == STATUS_PENDING else None,
        "processing_until": None,
        "error": None,
        "created_at": _now_iso(),
        "sent_at": None,
        "final_status": None,
    }


def _find_channel_entry(
    notifications: list[dict[str, Any]],
    channel: str,
    target: Optional[str],
) -> Optional[dict[str, Any]]:
    """Find an existing channel entry by channel + masked target."""
    masked = _mask_target(target)
    for entry in notifications:
        if entry.get("channel") == channel and entry.get("target") == masked:
            return entry
    return None


def _has_existing_entry(
    notifications: list[dict[str, Any]],
    channel: str,
    target: Optional[str],
    status: Optional[str] = None,
) -> bool:
    """Check if an entry already exists for channel + target (+ optional status)."""
    masked = _mask_target(target)
    for entry in notifications:
        if entry.get("channel") == channel and entry.get("target") == masked:
            if status is None or entry.get("status") == status:
                return True
    return False


def _finalize_entry(
    entry: dict[str, Any],
    attempts: list[dict[str, Any]],
    final_status: str,
) -> None:
    """Update a notification entry with delivery attempt results."""
    last = attempts[-1] if attempts else {}
    entry["attempts"] = int(entry.get("attempts", 0)) + len(attempts)
    entry["last_attempt_at"] = _now_iso()
    entry["last_error"] = last.get("error")
    entry["error"] = last.get("error")
    entry["status"] = final_status
    entry["final_status"] = final_status
    if final_status == STATUS_SENT:
        entry["sent_at"] = _now_iso()
    elif final_status == STATUS_FAILED:
        if int(entry.get("attempts", 0)) < int(entry.get("max_attempts", 5)):
            entry["next_retry_at"] = _next_retry_iso(int(entry.get("attempts", 0)))
    entry["processing_until"] = None


def resolve_email_recipients(
    notify: dict[str, Any] | None,
    tenant_emails: Optional[list[str]],
    creator_email: Optional[str],
) -> list[str]:
    """Resolve the email destinations using the documented precedence.

    Explicit rule targets win, then the tenant's alert list, then the operator
    who created the rule. Only the first non-empty source is used, which avoids
    emailing an entire tenant when an operator set a specific recipient on the
    rule. Whitespace is trimmed and duplicates are dropped case-insensitively.
    """
    raw_rule_targets = (notify or {}).get("emails")
    if isinstance(raw_rule_targets, str):
        raw_rule_targets = [raw_rule_targets]
    if not raw_rule_targets:
        single_target = (notify or {}).get("email")
        raw_rule_targets = [single_target] if single_target else []

    def _clean(values: Any) -> list[str]:
        if not values:
            return []
        if isinstance(values, str):
            values = values.split(",")
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in values:
            for text in [piece.strip() for piece in str(item).split(",")]:
                if not text:
                    continue
                key = text.lower()
                if key in seen:
                    continue
                seen.add(key)
                cleaned.append(text)
        return cleaned

    rule_recipients = _clean(raw_rule_targets)
    tenant_recipients = _clean(tenant_emails)
    if rule_recipients:
        return rule_recipients
    if tenant_recipients:
        return tenant_recipients
    return _clean([creator_email] if creator_email else [])


def _mask_target(target: Optional[str]) -> str:
    """Mask a sensitive delivery target for safe storage/display.

    Email addresses: local part replaced with ****, domain preserved.
    Webhook URLs: scheme + host preserved, path redacted.
    None/empty: empty string.
    """
    if not target:
        return ""
    if "@" in target and not target.startswith(("http://", "https://")):
        local, _, domain = target.rpartition("@")
        return f"****@{domain}" if domain else "****"
    try:
        from urllib.parse import urlparse

        parsed = urlparse(target)
        if parsed.scheme and parsed.netloc:
            return f"****@{parsed.netloc}"
    except Exception:
        pass
    return "****"


def _claim_entry(entry: dict[str, Any]) -> bool:
    """Claim a notification entry with a processing lease.

    Returns True if the claim succeeded (entry was not already being
    processed). Sets status to ``processing`` and records a lease expiry.
    """
    now = _now_iso()
    processing_until = entry.get("processing_until")
    if processing_until:
        # Already claimed and lease not expired.
        return False
    entry["status"] = STATUS_PROCESSING
    entry["processing_until"] = (
        datetime.now(timezone.utc) + timedelta(seconds=PROCESSING_LEASE_SECONDS)
    ).isoformat()
    return True


def _release_entry(entry: dict[str, Any]) -> None:
    """Release a processing lease on a notification entry."""
    entry["processing_until"] = None
    if entry.get("status") == STATUS_PROCESSING:
        entry["status"] = STATUS_FAILED


def get_overall_notification_status(
    notifications: list[dict[str, Any]],
) -> str:
    """Derive an overall notification status from per-channel entries."""
    if not notifications:
        return STATUS_PENDING

    statuses = [n.get("status") for n in notifications]

    if any(s == STATUS_PROCESSING for s in statuses):
        return STATUS_PROCESSING
    if all(s == STATUS_SENT for s in statuses):
        return STATUS_SENT
    if any(s == STATUS_SENT for s in statuses):
        return "partial"
    if any(s == STATUS_NOT_CONFIGURED for s in statuses):
        return STATUS_NOT_CONFIGURED
    if any(s in (STATUS_PENDING, STATUS_RETRYING, STATUS_FAILED) for s in statuses):
        if all(s == STATUS_FAILED for s in statuses):
            return STATUS_FAILED
        return "partial"
    return STATUS_FAILED


async def _persist_email_notification(
    session: AsyncSession,
    alert_obj: Alert,
    *,
    tenant: str,
    subject: str,
    recipient: str,
    result: dict[str, Any],
) -> None:
    """Record an email attempt in the existing ``email_notifications`` table."""
    if not is_valid_email(recipient):
        return
    status_value = result.get("status")
    if status_value == "sent":
        email_status = EmailStatus.SENT
    elif status_value == "failed":
        email_status = EmailStatus.FAILED
    else:
        return

    attempts = result.get("attempts") or []
    now = datetime.now(timezone.utc)
    notification_id = _email_notification_id(alert_obj.id, recipient)

    try:
        async with session.begin_nested():
            existing = await session.execute(
                select(EmailNotification).where(EmailNotification.id == notification_id)
            )
            row = existing.scalar_one_or_none()
            if row is None:
                row = EmailNotification(
                    id=notification_id,
                    alert_id=alert_obj.id,
                    email_type=EmailType.ALERT,
                    tenant=tenant,
                    recipient_email=recipient,
                    subject=subject[:500],
                    status=email_status,
                    attempts=0,
                )
                session.add(row)
            row.status = email_status
            row.attempts = int(row.attempts or 0) + max(1, len(attempts))
            row.last_attempt_at = now
            row.last_error = result.get("error")
            if email_status == EmailStatus.SENT:
                row.sent_at = now
            await session.flush()
    except Exception:
        logger.exception(
            "failed to persist email notification: alert=%s recipient=%s",
            alert_obj.id,
            recipient,
        )


async def _deliver_notifications(
    session: AsyncSession,
    alert_obj: Alert,
    *,
    rule_id: str,
    rule_name: str,
    severity: str,
    tenant: str,
    group_by: str,
    group_value: str,
    count: int,
    window_minutes: int,
    first_seen: datetime,
    last_seen: datetime,
    notify: dict[str, Any],
) -> list[dict[str, Any]]:
    """Deliver notifications for an alert across all configured channels.

    Both email and Discord/webhook are attempted independently. Each channel
    gets its own delivery record with independent status, retry tracking, and
    error handling. One channel's failure never prevents the other from being
    attempted.

    Discord/webhook delivery uses the global webhook URL from settings.
    Email delivery uses tenant-specific recipients from ``tenant.alert_emails``.
    """
    notifications: list[dict[str, Any]] = list(alert_obj.notifications or [])

    settings = get_settings()

    # Tenant configuration drives delivery targets. The tenant row holds the
    # alert email recipients and an optional per-tenant webhook override.
    tenant_row = None
    try:
        result = await session.execute(
            select(Tenant).where(Tenant.name == tenant)
        )
        tenant_row = result.scalar_one_or_none()
    except Exception:
        logger.exception("failed to load tenant %s for notifications", tenant)

    webhook_url = (
        tenant_row.alert_webhook_url if tenant_row is not None else None
    ) or settings.ALERT_WEBHOOK_URL

    # --- Discord / webhook delivery ---
    if webhook_url:
        payload = build_discord_payload(
            alert_id=alert_obj.id,
            rule={
                "id": rule_id,
                "name": rule_name,
                "description": alert_obj.description or rule_name,
                "severity": severity,
                "type": "threshold",
                "filter": (notify or {}).get("filter", {}),
                "group_by": group_by,
                "threshold": int((notify or {}).get("threshold", 5) or 5),
                "window_minutes": window_minutes,
            },
            tenant=tenant,
            severity=severity,
            group_by=group_by,
            group_value=str(group_value),
            count=int(count),
            window_minutes=window_minutes,
            first_seen=(first_seen or last_seen).isoformat(),
            last_seen=(last_seen or first_seen).isoformat(),
            link=build_alert_link(alert_obj.id),
        )

        try:
            attempts = await send_webhook(
                webhook_url=webhook_url, payload=payload
            )
        except Exception as exc:
            logger.exception("webhook delivery crashed: alert=%s", alert_obj.id)
            attempts = [
                {
                    "attempt": 1,
                    "timestamp": _now_iso(),
                    "status": "failed",
                    "http_code": None,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            ]

        last = attempts[-1] if attempts else {}
        final_status = last.get("status") or "failed"

        entry = _new_channel_entry(
            channel="webhook", target=webhook_url, status=STATUS_PENDING
        )
        _finalize_entry(entry, attempts, final_status)
        notifications.append(entry)
    else:
        if not _has_existing_entry(notifications, "webhook", None, STATUS_NOT_CONFIGURED):
            entry = _new_channel_entry(
                channel="webhook", target=None, status=STATUS_NOT_CONFIGURED
            )
            notifications.append(entry)
        entry = _find_channel_entry(notifications, "webhook", None)
        entry["status"] = STATUS_NOT_CONFIGURED
        entry["error"] = "missing_webhook_url"
        entry["final_status"] = STATUS_NOT_CONFIGURED
        entry["next_retry_at"] = None

    # --- Email delivery ---
    # Recipient precedence: explicit rule targets -> tenant alert list ->
    # the operator who created the rule. The first non-empty source wins, so a
    # rule with explicit recipients does not spray the whole tenant list.
    tenant_recipients = list(
        (tenant_row.alert_emails if tenant_row is not None else None) or []
    )
    creator_email: Optional[str] = None
    if not (notify or {}).get("emails") and not (notify or {}).get("email") and not tenant_recipients:
        try:
            creator_result = await session.execute(
                select(AlertRule.created_by).where(AlertRule.id == rule_id)
            )
            creator_email = creator_result.scalar_one_or_none()
        except Exception:
            logger.exception("failed to load creator for rule %s", rule_id)

    email_recipients = resolve_email_recipients(
        notify, tenant_recipients, creator_email
    )

    if email_recipients:
        for email_recipient in email_recipients:
            if not is_valid_email(email_recipient):
                entry = _find_channel_entry(notifications, "email", email_recipient)
                if entry is None:
                    entry = _new_channel_entry(
                        channel="email",
                        target=email_recipient,
                        status=STATUS_FAILED,
                    )
                    notifications.append(entry)
                    entry["max_attempts"] = MAX_DELIVERY_ATTEMPTS
                    entry["processing_until"] = None
                    entry["error"] = None
                entry["status"] = STATUS_FAILED
                entry["error"] = "invalid_recipient"
                entry["final_status"] = STATUS_FAILED
                continue

            subject = f"[{severity.upper()}] Security Alert — {rule_name} | Logs Manager"
            alert_description = alert_obj.description or rule_name
            rule_dict = {
                "id": rule_id,
                "name": rule_name,
                "description": alert_description,
                "severity": severity,
                "type": "threshold",
                "filter": (notify or {}).get("filter", {}),
                "group_by": group_by,
                "threshold": int((notify or {}).get("threshold", 5) or 5),
                "window_minutes": window_minutes,
            }
            html_body = build_alert_email_html(
                alert_id=alert_obj.id,
                rule=rule_dict,
                tenant=tenant,
                severity=severity,
                group_by=group_by,
                group_value=str(group_value),
                count=int(count),
                window_minutes=window_minutes,
                first_seen=(first_seen or last_seen).isoformat(),
                last_seen=(last_seen or first_seen).isoformat(),
                link=build_alert_link(alert_obj.id),
            )
            text_body = build_alert_email_text(
                alert_id=alert_obj.id,
                rule=rule_dict,
                tenant=tenant,
                severity=severity,
                group_by=group_by,
                group_value=str(group_value),
                count=int(count),
                window_minutes=window_minutes,
                first_seen=(first_seen or last_seen).isoformat(),
                last_seen=(last_seen or first_seen).isoformat(),
                link=build_alert_link(alert_obj.id),
            )
            try:
                email_result = await send_email_notification(
                    recipient=email_recipient,
                    subject=subject,
                    html_body=html_body,
                    text_body=text_body,
                )
            except Exception as exc:
                logger.exception("email delivery crashed: alert=%s", alert_obj.id)
                email_result = {
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "attempts": [],
                }

            attempts = email_result.get("attempts") or []
            last = attempts[-1] if attempts else {}
            final_status = (
                last.get("status")
                or email_result.get("status")
                or STATUS_FAILED
            )

            entry = append_notification(
                notifications, "email", attempts, email_recipient
            )
            entry["max_attempts"] = MAX_DELIVERY_ATTEMPTS
            entry["next_retry_at"] = None
            entry["processing_until"] = None
            _finalize_entry(entry, attempts, final_status)
            # ``skipped`` / ``not_configured`` results carry no attempts, so
            # surface the provider's reason instead of leaving the badge mute.
            if email_result.get("error"):
                entry["error"] = email_result["error"]
                entry["last_error"] = email_result["error"]

            await _persist_email_notification(
                session,
                alert_obj,
                tenant=tenant,
                subject=subject,
                recipient=email_recipient,
                result=email_result,
            )
    else:
        if not _has_existing_entry(notifications, "email", None, STATUS_NOT_CONFIGURED):
            entry = _new_channel_entry(
                channel="email",
                target=None,
                status=STATUS_NOT_CONFIGURED,
            )
            notifications.append(entry)
            entry["max_attempts"] = MAX_DELIVERY_ATTEMPTS
            entry["processing_until"] = None
            entry["error"] = None
        entry = _find_channel_entry(notifications, "email", None)
        entry["status"] = STATUS_NOT_CONFIGURED
        entry["error"] = "missing_email_recipient"
        entry["final_status"] = STATUS_NOT_CONFIGURED
        entry["next_retry_at"] = None

    alert_obj.notifications = notifications
    await session.flush()
    return notifications


async def create_or_update_alert(
    session: AsyncSession,
    *,
    rule_id: str,
    rule_name: str,
    rule_severity: str,
    tenant: str,
    group_by: str,
    group_value: str,
    count: int,
    first_seen: datetime,
    last_seen: datetime,
    evidence_ids: list[str],
    tags: list[str],
    window_minutes: int,
    notify: dict[str, Any],
    now: datetime,
) -> dict[str, Any]:
    dedupe_key = f"{rule_id}:{tenant}:{str(group_value)}"
    severity = str(rule_severity or "medium")

    cooldown_minutes = int((notify or {}).get("cooldown_minutes", 15) or 15)
    cooldown_start = now - timedelta(minutes=cooldown_minutes)

    def _merge_event_ids(existing_ids: list[str] | None, new_ids: list[str]) -> list[str]:
        merged = list(
            dict.fromkeys(
                list(existing_ids or [])
                + [eid for eid in new_ids if eid not in (existing_ids or [])]
            )
        )
        return merged[:100]

    existing = await session.execute(
        select(Alert).where(
            Alert.dedupe_key == dedupe_key,
            Alert.status != AlertStatus.RESOLVED,
        )
    )
    existing_alert = existing.scalar_one_or_none()

    if existing_alert:
        was_within_cooldown = (
            existing_alert.last_seen is not None
            and existing_alert.last_seen >= cooldown_start
        )

        new_eids = [
            eid for eid in evidence_ids
            if eid not in (existing_alert.event_ids or [])
        ]
        existing_alert.count = int(existing_alert.count or 0) + len(new_eids)
        existing_alert.last_seen = last_seen or now
        existing_alert.event_ids = _merge_event_ids(existing_alert.event_ids, evidence_ids)
        # Keep the human-readable narrative in sync with the live count; it was
        # previously frozen at creation time and contradicted ``count``.
        existing_alert.description = (
            f"[{rule_name}] threshold reached for {group_by}={group_value} "
            f"({int(existing_alert.count)} events in {window_minutes} min)"
        )
        await session.flush()

        notified = False
        if not was_within_cooldown:
            await _deliver_notifications(
                session,
                existing_alert,
                rule_id=rule_id,
                rule_name=rule_name,
                severity=severity,
                tenant=tenant,
                group_by=group_by,
                group_value=str(group_value),
                count=int(count),
                window_minutes=window_minutes,
                first_seen=first_seen or now,
                last_seen=last_seen or now,
                notify=notify,
            )
            notified = True

        return {
            "id": existing_alert.id,
            "rule_id": rule_id,
            "tenant": tenant,
            "dedupe_key": dedupe_key,
            "group_value": str(group_value),
            "count": int(existing_alert.count),
            "status": existing_alert.status,
            "notified": notified,
        }

    alert_obj = Alert(
        id=uuid.uuid4().hex[:25],
        rule_id=rule_id,
        tenant=tenant,
        title=f"Alert: {rule_name}",
        description=f"[{rule_name}] threshold reached for {group_by}={group_value} "
        f"({count} events in {window_minutes} min)",
        severity=severity,
        status=AlertStatus.OPEN,
        event_ids=evidence_ids[:100],
        dedupe_key=dedupe_key,
        group_value=str(group_value),
        count=int(count),
        first_seen=first_seen or now,
        last_seen=last_seen or now,
        tags=tags[:50],
        notifications=[],
    )
    session.add(alert_obj)

    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError:
        existing = await session.execute(
            select(Alert).where(
                Alert.dedupe_key == dedupe_key,
                Alert.status != AlertStatus.RESOLVED,
            )
        )
        existing_alert = existing.scalar_one_or_none()
        if existing_alert is None:
            raise
        new_eids = [
            eid for eid in evidence_ids
            if eid not in (existing_alert.event_ids or [])
        ]
        existing_alert.count = int(existing_alert.count or 0) + len(new_eids)
        existing_alert.last_seen = last_seen or now
        existing_alert.event_ids = _merge_event_ids(existing_alert.event_ids, evidence_ids)
        # Keep the human-readable narrative in sync with the live count; it was
        # previously frozen at creation time and contradicted ``count``.
        existing_alert.description = (
            f"[{rule_name}] threshold reached for {group_by}={group_value} "
            f"({int(existing_alert.count)} events in {window_minutes} min)"
        )
        await session.flush()

        was_within_cooldown = (
            existing_alert.last_seen is not None
            and existing_alert.last_seen >= cooldown_start
        )
        notified = False
        if not was_within_cooldown:
            await _deliver_notifications(
                session,
                existing_alert,
                rule_id=rule_id,
                rule_name=rule_name,
                severity=severity,
                tenant=tenant,
                group_by=group_by,
                group_value=str(group_value),
                count=int(count),
                window_minutes=window_minutes,
                first_seen=first_seen or now,
                last_seen=last_seen or now,
                notify=notify,
            )
            notified = True

        return {
            "id": existing_alert.id,
            "rule_id": rule_id,
            "tenant": tenant,
            "dedupe_key": dedupe_key,
            "group_value": str(group_value),
            "count": int(existing_alert.count),
            "status": existing_alert.status,
            "notified": notified,
        }

    await _deliver_notifications(
        session,
        alert_obj,
        rule_id=rule_id,
        rule_name=rule_name,
        severity=severity,
        tenant=tenant,
        group_by=group_by,
        group_value=str(group_value),
        count=int(count),
        window_minutes=window_minutes,
        first_seen=first_seen or now,
        last_seen=last_seen or now,
        notify=notify,
    )

    return {
        "id": alert_obj.id,
        "rule_id": rule_id,
        "tenant": tenant,
        "dedupe_key": dedupe_key,
        "group_value": str(group_value),
        "count": int(count),
        "status": "open",
        "notified": True,
    }