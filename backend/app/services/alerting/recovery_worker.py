"""Persistent notification recovery worker.

Recovers undelivered or interrupted notifications after worker restarts,
network outages, or provider failures. Scans persisted alert records for
per-channel notification entries that are pending, retrying, or have expired
processing leases, and retries delivery using the same secure transport.

This worker is independent of the alert evaluation loop — it does not
generate new alerts, it only recovers notification deliveries for alerts
that have already been persisted.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import async_session_maker
from app.models.alert import Alert, AlertRule
from app.models.tenant import Tenant
from app.services.email_templates import build_alert_email_html, build_alert_email_text
from app.services.alerting.alerter import (
    _claim_entry,
    _find_channel_entry,
    _mask_target,
    _new_channel_entry,
    _next_retry_iso,
    _now_iso,
    _release_entry,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_PROCESSING,
    STATUS_RETRYING,
    _deliver_notifications,
    build_alert_link,
)

logger = logging.getLogger(__name__)

# How far back to scan for alerts with pending notifications.
RECOVERY_LOOKBACK_HOURS = 24

# How often to run the recovery sweep.
RECOVERY_INTERVAL_SECONDS = 300

# Maximum age (hours) for a notification to remain retryable.
MAX_NOTIFICATION_AGE_HOURS = 168  # 7 days


def _is_entry_retryable(entry: dict[str, Any], now: datetime) -> bool:
    """Determine if a notification entry should be retried now."""
    status = entry.get("status")
    if status not in (STATUS_PENDING, STATUS_RETRYING, STATUS_FAILED):
        return False

    # If there's an active processing lease that hasn't expired, skip.
    processing_until = entry.get("processing_until")
    if processing_until:
        try:
            lease_expires = datetime.fromisoformat(processing_until)
            if lease_expires > now:
                return False
        except (ValueError, TypeError):
            pass  # Corrupt lease — treat as claimable

    # Check next_retry_at if set.
    next_retry_at = entry.get("next_retry_at")
    if next_retry_at:
        try:
            retry_time = datetime.fromisoformat(next_retry_at)
            if retry_time > now:
                return False
        except (ValueError, TypeError):
            pass  # Corrupt timestamp — treat as retryable

    # Check max attempts.
    attempts = int(entry.get("attempts", 0))
    max_attempts = int(entry.get("max_attempts", 5))
    if attempts >= max_attempts:
        return False

    # Check age — don't retry forever.
    created_at = entry.get("created_at")
    if created_at:
        try:
            created_time = datetime.fromisoformat(created_at)
            if now - created_time > timedelta(hours=MAX_NOTIFICATION_AGE_HOURS):
                return False
        except (ValueError, TypeError):
            pass

    return True


async def _recover_alert_notifications(
    session: AsyncSession,
    alert: Alert,
    now: datetime,
) -> int:
    """Recover pending/failed notifications for a single alert.

    Returns the number of notification entries that were retried.
    """
    notifications = list(alert.notifications or [])
    if not notifications:
        return 0

    # We need the rule's notify config to know webhook_url and email recipient.
    # The alert doesn't store notify directly, so we need to look up the rule.
    from app.models.alert import AlertRule

    rule_result = await session.execute(
        select(AlertRule).where(AlertRule.id == alert.rule_id)
    )
    rule = rule_result.scalar_one_or_none()
    if rule is None:
        logger.warning(
            "notification recovery: alert %s has no rule %s",
            alert.id,
            alert.rule_id,
        )
        return 0

    notify = rule.notify or {}

    # Delivery targets are tenant-scoped, exactly like the live alert path.
    # Older entries may only carry a masked target, so match it against the
    # tenant's configured recipients (or the legacy rule notify email).
    tenant_result = await session.execute(
        select(Tenant).where(Tenant.name == alert.tenant)
    )
    tenant_row = tenant_result.scalar_one_or_none()
    settings = get_settings()
    webhook_url = (
        (tenant_row.alert_webhook_url if tenant_row is not None else None)
        or settings.ALERT_WEBHOOK_URL
        or notify.get("webhook_url")
    )
    tenant_recipients = (
        list(tenant_row.alert_emails or []) if tenant_row is not None else []
    )
    legacy_email = notify.get("email")

    def resolve_email_recipient(masked_target: str | None) -> str | None:
        if not masked_target:
            return None
        for candidate in [*tenant_recipients, legacy_email]:
            if candidate and _mask_target(candidate) == masked_target:
                return candidate
        if len(tenant_recipients) == 1:
            return tenant_recipients[0]
        return None

    retried = 0
    changed = False

    for entry in notifications:
        if not _is_entry_retryable(entry, now):
            continue

        # Claim the entry with a processing lease.
        if not _claim_entry(entry):
            continue

        channel = entry.get("channel")
        target = entry.get("target")
        email_recipient = (
            resolve_email_recipient(target) if channel == "email" else None
        )

        try:
            provider_status: Optional[str] = None
            provider_error: Optional[str] = None
            if channel == "webhook" and webhook_url:
                from app.services.notifier import (
                    build_discord_payload,
                    build_webhook_payload,
                    send_webhook,
                )

                use_discord = bool(notify.get("discord"))
                group_by = getattr(rule, "group_by", "src_ip") or "src_ip"
                if use_discord:
                    payload = build_discord_payload(
                        alert_id=alert.id,
                        rule={
                            "id": alert.rule_id,
                            "name": getattr(rule, "name", "Unknown Rule"),
                            "description": alert.description
                            or getattr(rule, "name", "Unknown Rule"),
                            "severity": alert.severity,
                            "type": "threshold",
                            "filter": notify.get("filter", {}),
                            "group_by": group_by,
                            "threshold": int(notify.get("threshold", 5) or 5),
                            "window_minutes": int(
                                getattr(rule, "window_minutes", 5) or 5
                            ),
                        },
                        tenant=alert.tenant,
                        severity=alert.severity,
                        group_by=group_by,
                        group_value=str(alert.group_value or ""),
                        count=int(alert.count or 0),
                        window_minutes=int(getattr(rule, "window_minutes", 5) or 5),
                        first_seen=(
                            alert.first_seen.isoformat()
                            if alert.first_seen
                            else alert.last_seen.isoformat()
                            if alert.last_seen
                            else ""
                        ),
                        last_seen=(
                            alert.last_seen.isoformat()
                            if alert.last_seen
                            else alert.first_seen.isoformat()
                            if alert.first_seen
                            else ""
                        ),
                        link=build_alert_link(alert.id),
                    )
                else:
                    payload = build_webhook_payload(
                        alert_id=alert.id,
                        rule={
                            "id": alert.rule_id,
                            "name": getattr(rule, "name", "Unknown Rule"),
                            "description": alert.description
                            or getattr(rule, "name", "Unknown Rule"),
                            "severity": alert.severity,
                            "type": "threshold",
                            "filter": notify.get("filter", {}),
                            "group_by": group_by,
                            "threshold": int(notify.get("threshold", 5) or 5),
                            "window_minutes": int(
                                getattr(rule, "window_minutes", 5) or 5
                            ),
                        },
                        tenant=alert.tenant,
                        severity=alert.severity,
                        group_by=group_by,
                        group_value=str(alert.group_value or ""),
                        count=int(alert.count or 0),
                        window_minutes=int(getattr(rule, "window_minutes", 5) or 5),
                        first_seen=(
                            alert.first_seen.isoformat()
                            if alert.first_seen
                            else alert.last_seen.isoformat()
                            if alert.last_seen
                            else ""
                        ),
                        last_seen=(
                            alert.last_seen.isoformat()
                            if alert.last_seen
                            else alert.first_seen.isoformat()
                            if alert.first_seen
                            else ""
                        ),
                        link=build_alert_link(alert.id),
                    )

                attempts = await send_webhook(
                    webhook_url=webhook_url, payload=payload
                )
            elif channel == "email" and email_recipient:
                from app.services.notifier import send_email_notification

                settings = get_settings()
                group_by = getattr(rule, "group_by", "src_ip") or "src_ip"
                rule_name = getattr(rule, "name", "Unknown Rule")
                rule_dict = {
                    "id": alert.rule_id,
                    "name": rule_name,
                    "description": alert.description or rule_name,
                    "severity": alert.severity,
                    "type": "threshold",
                    "filter": notify.get("filter", {}),
                    "group_by": group_by,
                    "threshold": int(notify.get("threshold", 5) or 5),
                    "window_minutes": int(getattr(rule, "window_minutes", 5) or 5),
                }
                html_body = build_alert_email_html(
                    alert_id=alert.id,
                    rule=rule_dict,
                    tenant=alert.tenant,
                    severity=alert.severity,
                    group_by=group_by,
                    group_value=str(alert.group_value or ""),
                    count=int(alert.count or 0),
                    window_minutes=int(getattr(rule, "window_minutes", 5) or 5),
                    first_seen=(
                        alert.first_seen.isoformat()
                        if alert.first_seen
                        else alert.last_seen.isoformat()
                        if alert.last_seen
                        else ""
                    ),
                    last_seen=(
                        alert.last_seen.isoformat()
                        if alert.last_seen
                        else alert.first_seen.isoformat()
                        if alert.first_seen
                        else ""
                    ),
                    link=build_alert_link(alert.id),
                )
                text_body = build_alert_email_text(
                    alert_id=alert.id,
                    rule=rule_dict,
                    tenant=alert.tenant,
                    severity=alert.severity,
                    group_by=group_by,
                    group_value=str(alert.group_value or ""),
                    count=int(alert.count or 0),
                    window_minutes=int(getattr(rule, "window_minutes", 5) or 5),
                    first_seen=(
                        alert.first_seen.isoformat()
                        if alert.first_seen
                        else alert.last_seen.isoformat()
                        if alert.last_seen
                        else ""
                    ),
                    last_seen=(
                        alert.last_seen.isoformat()
                        if alert.last_seen
                        else alert.first_seen.isoformat()
                        if alert.first_seen
                        else ""
                    ),
                    link=build_alert_link(alert.id),
                )

                email_result = await send_email_notification(
                    recipient=email_recipient,
                    subject=f"[{get_settings().DEPLOYMENT_MODE.upper()}] [{alert.severity.upper()}] {getattr(rule, 'name', 'Unknown Rule')}",
                    html_body=html_body,
                    text_body=text_body,
                )
                attempts = email_result.get("attempts") or []
                provider_status = email_result.get("status")
                provider_error = email_result.get("error")
            else:
                # Not configured — skip.
                _release_entry(entry)
                continue

            last = attempts[-1] if attempts else {}
            final_status = last.get("status") or provider_status or "failed"
            entry["attempts"] = int(entry.get("attempts", 0)) + len(attempts)
            entry["last_attempt_at"] = _now_iso()
            entry["last_error"] = last.get("error") or provider_error
            entry["error"] = entry["last_error"]

            if final_status == "sent":
                entry["status"] = "sent"
                entry["sent_at"] = _now_iso()
                entry["final_status"] = "sent"
                _release_entry(entry)
            elif final_status == "failed":
                entry["status"] = "failed"
                entry["final_status"] = "failed"
                _release_entry(entry)
                # Schedule retry if under max attempts
                if int(entry.get("attempts", 0)) < int(
                    entry.get("max_attempts", 5)
                ):
                    entry["next_retry_at"] = _next_retry_iso(
                        int(entry.get("attempts", 0))
                    )
                    entry["status"] = "retrying"
            else:
                _release_entry(entry)

            retried += 1
            changed = True

        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "notification recovery failed: alert=%s channel=%s",
                alert.id,
                channel,
            )
            _release_entry(entry)
            entry["last_error"] = f"{type(exc).__name__}: {exc}"
            entry["error"] = entry["last_error"]
            changed = True

    if changed:
        alert.notifications = notifications
        await session.flush()

    return retried


async def notification_recovery(session: AsyncSession) -> int:
    """Recover pending/failed notifications for the current session.
    
    Scans for notifications older than RECOVERY_LOOKBACK_HOURS that are in 
    pending/retrying/failed status and attempts to re-deliver them.
    
    Intended to be called from notification_recovery_loop() which handles
    the interval timing.
    
    Returns the number of notification entries that were retried.
    """
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=RECOVERY_LOOKBACK_HOURS)
    
    result = await session.execute(
        select(Alert).where(Alert.triggered_at >= cutoff)
    )
    alerts = result.scalars().all()
    
    total_retried = 0
    for alert in alerts:
        try:
            retry_count = await _recover_alert_notifications(session, alert, now)
            total_retried += retry_count
        except Exception as exc:  # noqa: BLE001 - never crash the recovery sweep
            logger.exception(
                "notification recovery error for alert %s: %s", alert.id, exc
            )
    
    if total_retried:
        logger.info(
            "notification recovery: retried %d notification(s)", total_retried
        )
    
    return total_retried
