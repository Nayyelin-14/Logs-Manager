"""Premium HTML and plain-text email templates for Mini SIEM security alerts.

These templates are used by the alerting notifier to send Resend email
notifications. All untrusted event content is HTML-escaped to prevent
injection. Templates use a table-based layout with inline CSS for maximum
compatibility with Gmail desktop and mobile.

Design system:
- Navy header with Mini SIEM branding
- Severity badge matching Discord colors
- Clear heading hierarchy
- 600-640px max content width, 15-16px body text
- Plain-text fallback included
"""

from __future__ import annotations

import html
from datetime import datetime, timezone
from typing import Any, Optional


def _escape(value: Any) -> str:
    """Safely HTML-escape an arbitrary value."""
    return html.escape(str(value) if value is not None else "")


def _short_ref(alert_id: str, length: int = 8) -> str:
    """Return a short, safe alert reference (first N hex chars)."""
    if not alert_id:
        return "unknown"
    return str(alert_id)[:length]


def _format_timestamp(iso_value: Optional[str]) -> str:
    """Format an ISO-8601 timestamp into a readable UTC date/time string."""
    if not iso_value:
        return "unknown"
    try:
        dt = datetime.fromisoformat(str(iso_value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return str(iso_value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _count_label(count: int) -> str:
    """Return singular/plural event count label."""
    return "event" if int(count) == 1 else "events"


# Severity design system — centralized, shared with Discord.
SEVERITY_DESIGN = {
    "critical": {
        "label": "Critical",
        "color": "#dc2626",
        "bg": "#fef2f2",
        "border": "#fecaca",
    },
    "high": {
        "label": "High",
        "color": "#f97316",
        "bg": "#fff7ed",
        "border": "#fdba74",
    },
    "medium": {
        "label": "Medium",
        "color": "#eab308",
        "bg": "#fefce8",
        "border": "#fde047",
    },
    "low": {
        "label": "Low",
        "color": "#2563eb",
        "bg": "#eff6ff",
        "border": "#bfdbfe",
    },
}
DEFAULT_SEVERITY = "medium"


def get_severity_design(severity: str) -> dict[str, str]:
    """Return the severity design entry for a given severity string."""
    return SEVERITY_DESIGN.get(str(severity or DEFAULT_SEVERITY).lower(), SEVERITY_DESIGN[DEFAULT_SEVERITY])


# Context-aware alert content: titles, summaries, and investigation guidance
# keyed by detected alert type. Supports all existing rule types and log sources.
ALERT_TYPE_CONTENT = {
    "bruteforce": {
        "title_template": "Brute-force login attempts from {group_value}",
        "summary_template": "Repeated failed authentication attempts detected from a single source IP within the detection window.",
        "investigation": (
            "Review the source IP for repeated failed logins. Check whether the "
            "activity matches a known admin or scanner. If suspicious, block the "
            "source IP and force a password reset."
        ),
    },
    "ad_failed_login": {
        "title_template": "Active Directory failed logins from {group_value}",
        "summary_template": "Repeated failed domain logons detected from a single source IP.",
        "investigation": (
            "Review the domain controller security log for the failed logons. "
            "Check whether the account is targeted for password spraying. "
            "If suspicious, lock the account and investigate the source IP."
        ),
    },
    "malware": {
        "title_template": "Malware detected on {group_value}",
        "summary_template": "Endpoint security detection identified malicious activity on the affected host.",
        "investigation": (
            "Isolate the affected host from the network. Scan the host with "
            "updated antivirus definitions. Review process execution and file "
            "change history."
        ),
    },
    "iam": {
        "title_template": "Sensitive IAM change by {group_value}",
        "summary_template": "An IAM identity or policy change was detected that may affect access controls.",
        "investigation": (
            "Review the IAM change for unauthorized user creation. Check "
            "CloudTrail for the actor and source IP. If unexpected, revoke the "
            "new user's access immediately."
        ),
    },
    "link_down": {
        "title_template": "Network interface down on {group_value}",
        "summary_template": "A router or switch interface has lost carrier and is administratively down.",
        "investigation": (
            "Check the physical interface and cabling on the affected device. "
            "Review interface error counters and recent config changes. Escalate "
            "to network operations if the link does not recover."
        ),
    },
    "firewall_deny": {
        "title_template": "Firewall deny activity from {group_value}",
        "summary_template": "Repeated traffic denied by the firewall from a single source IP.",
        "investigation": (
            "Review the denied traffic for reconnaissance or attack patterns. "
            "Check whether the source IP is known or expected. "
            "If suspicious, update firewall rules to block the source."
        ),
    },
    "m365_auth": {
        "title_template": "Suspicious Microsoft 365 authentication from {group_value}",
        "summary_template": "Unusual sign-in activity detected in Microsoft 365 audit logs.",
        "investigation": (
            "Review the sign-in for unusual location, time, or device. Check "
            "conditional access policies and MFA enrollment. "
            "If suspicious, force a password reset and review sign-in logs."
        ),
    },
}

DEFAULT_ALERT_TYPE_CONTENT = {
    "title_template": "Security alert: {group_value}",
    "summary_template": "Threshold reached: {count} {count_label} detected for {group_label} {group_value} within {window_minutes} minutes.",
    "investigation": (
        "Review the matched events for the grouped resource. Check related logs "
        "from the same source within the detection window. Confirm whether the "
        "activity is expected or requires escalation."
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
    if "link" in name and ("down" in name):
        return "link_down"
    if "firewall" in name or "deny" in name:
        return "firewall_deny"
    if "m365" in name or "microsoft 365" in name or "office 365" in name:
        return "m365_auth"
    if "ad " in name or "active directory" in name:
        return "ad_failed_login"
    return "default"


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
    """Build a shared notification context used by Discord and email templates."""
    rule_dict = rule if isinstance(rule, dict) else {}
    rule_name = str(rule_dict.get("name", "Unknown Rule"))
    severity_lower = str(severity or DEFAULT_SEVERITY).lower()
    severity_design = get_severity_design(severity_lower)
    count_int = int(count or 0)
    group_label_map = {
        "src_ip": "Source IP",
        "user_name": "Username",
        "host": "Host",
    }
    group_label = group_label_map.get(group_by, group_by or "group")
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
        "severity_color": severity_design["color"],
        "severity_bg": severity_design["bg"],
        "severity_border": severity_design["border"],
        "tenant": str(tenant or "unknown"),
        "source": str(source) if source else None,
        "group_label": group_label,
        "group_value": str(group_value) if group_value else "unknown",
        "count": count_int,
        "count_label": _count_label(count_int),
        "window_minutes": int(window_minutes or 0),
        "first_seen": _format_timestamp(first_seen),
        "last_seen": _format_timestamp(last_seen),
        "link": str(link or ""),
        "description": str(rule_dict.get("description", "")),
        "investigation": type_content["investigation"],
        "alert_type": alert_type,
        "title": title,
        "summary": summary,
    }


def build_alert_email_html(
    *,
    alert_id: str,
    rule: dict[str, Any],
    tenant: str,
    severity: str,
    group_by: str,
    group_value: str,
    count: int,
    window_minutes: int,
    first_seen: str,
    last_seen: str,
    link: str,
    source: Optional[str] = None,
) -> str:
    """Build a modern professional HTML email for a security alert.

    Template structure:
    A. Dark navy branded header with Logs Manager + Mini SIEM branding
    B. Alert ref bar (security notification label + short ref)
    C. Severity pill + headline + summary
    D. Key metrics row (matched events, detection window, severity)
    E. Alert details table (conditional rows for optional fields)
    F. Recommended response card
    G. Investigate Security Alert button
    H. Dark navy footer with automatic-generation notice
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

    sev = _escape(ctx["severity_label"])
    sev_color = ctx["severity_color"]
    sev_bg = ctx["severity_bg"]
    sev_border = ctx["severity_border"]
    rule_esc = _escape(ctx["rule_name"])
    tenant_esc = _escape(ctx["tenant"])
    desc_esc = _escape(ctx["description"] or ctx["summary"])
    group_by_esc = _escape(ctx["group_label"])
    group_value_esc = _escape(ctx["group_value"])
    alert_id_short = ctx["alert_ref"]
    link_esc = _escape(link or "#")
    count_int = ctx["count"]

    # Build detail rows dynamically; skip optional fields with no data.
    detail_rows: list[str] = []

    # Grouping field + value (always present from context).
    detail_rows.append(
        f"<tr>"
        f"<td style=\"padding: 5px 0; font-size: 12px; color: #64748b; width: 30%;\">{group_by_esc}</td>"
        f"<td style=\"padding: 5px 0; font-size: 13px; color: #0f172a; font-weight: 600;\">{group_value_esc}</td>"
        f"</tr>"
    )

    # Tenant (always present).
    detail_rows.append(
        f"<tr>"
        f"<td style=\"padding: 5px 0; font-size: 12px; color: #64748b;\">Tenant</td>"
        f"<td style=\"padding: 5px 0; font-size: 13px; color: #0f172a;\">{tenant_esc}</td>"
        f"</tr>"
    )

    # Detection rule (always present).
    detail_rows.append(
        f"<tr>"
        f"<td style=\"padding: 5px 0; font-size: 12px; color: #64748b;\">Detection Rule</td>"
        f"<td style=\"padding: 5px 0; font-size: 13px; color: #0f172a; font-weight: 600;\">{rule_esc}</td>"
        f"</tr>"
    )

    # Alert reference (always present).
    detail_rows.append(
        f"<tr>"
        f"<td style=\"padding: 5px 0; font-size: 12px; color: #64748b;\">Alert Reference</td>"
        f"<td style=\"padding: 5px 0; font-size: 13px; color: #0f172a; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;\">{alert_id_short}</td>"
        f"</tr>"
    )

    # Source IP / log source (optional — only when available).
    if ctx["source"]:
        source_esc = _escape(ctx["source"])
        detail_rows.append(
            f"<tr>"
            f"<td style=\"padding: 5px 0; font-size: 12px; color: #64748b;\">Log Source</td>"
            f"<td style=\"padding: 5px 0; font-size: 13px; color: #0f172a;\">{source_esc}</td>"
            f"</tr>"
        )

    # First seen (always present, may be "unknown").
    detail_rows.append(
        f"<tr>"
        f"<td style=\"padding: 5px 0; font-size: 12px; color: #64748b;\">First Seen</td>"
        f"<td style=\"padding: 5px 0; font-size: 13px; color: #0f172a;\">{ctx['first_seen']}</td>"
        f"</tr>"
    )

    # Last seen (always present, may be "unknown").
    detail_rows.append(
        f"<tr>"
        f"<td style=\"padding: 5px 0; font-size: 12px; color: #64748b;\">Last Seen</td>"
        f"<td style=\"padding: 5px 0; font-size: 13px; color: #0f172a;\">{ctx['last_seen']}</td>"
        f"</tr>"
    )

    detail_rows_html = "\n".join(detail_rows)

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Logs Manager — Security Alert</title>
</head>
<body style="margin: 0; padding: 0; background-color: #f8fafc; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; line-height: 1.5;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f8fafc; padding: 16px 0;">
    <tr>
      <td align="center" style="padding: 0 12px;">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width: 640px; background-color: #ffffff; border-radius: 10px; overflow: hidden; border: 1px solid #e2e8f0;">

          <!-- A. Premium Dark Header + Ref Bar (combined) -->
          <tr>
            <td style="background-color: #0f172a; padding: 18px 22px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td style="padding: 0;">
                    <div style="font-size: 18px; font-weight: 800; color: #ffffff; letter-spacing: -0.5px;">Logs Manager</div>
                    <div style="font-size: 11px; color: #94a3b8; font-weight: 500; margin-top: 2px;">Mini SIEM · Security Operations Center</div>
                  </td>
                  <td align="right" style="padding: 0;">
                    <span style="display: inline-block; padding: 5px 12px; border-radius: 6px; background-color: {sev_color}; color: #ffffff; font-size: 11px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.5px;">{sev}</span>
                    <div style="font-size: 10px; color: #94a3b8; margin-top: 4px;">Ref: {alert_id_short}</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- B. Severity + Title + Summary -->
          <tr>
            <td style="padding: 18px 22px 0 22px;">
              <span style="display: inline-block; padding: 4px 10px; border-radius: 5px; background-color: {sev_bg}; border: 1px solid {sev_border}; color: {sev_color}; font-size: 10px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.5px;">{sev}</span>
              <h1 style="font-size: 18px; font-weight: 800; color: #0f172a; margin: 7px 0 5px 0; line-height: 1.3;">{ctx['title']}</h1>
              <p style="font-size: 13.5px; color: #475569; line-height: 1.5; margin: 0;">{desc_esc}</p>
            </td>
          </tr>

          <!-- C. Key Metrics -->
          <tr>
            <td style="padding: 12px 22px; background-color: #f1f5f9;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td width="33%" style="padding: 0 5px;">
                    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #ffffff; border-radius: 6px; border: 1px solid #e2e8f0; padding: 10px 8px;">
                      <tr>
                        <td align="center">
                          <div style="font-size: 9px; color: #94a3b8; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px;">Matched Events</div>
                          <div style="font-size: 20px; font-weight: 800; color: #0f172a; margin-top: 3px;">{count_int} {ctx['count_label']}</div>
                        </td>
                      </tr>
                    </table>
                  </td>
                  <td width="33%" style="padding: 0 5px;">
                    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #ffffff; border-radius: 6px; border: 1px solid #e2e8f0; padding: 10px 8px;">
                      <tr>
                        <td align="center">
                          <div style="font-size: 9px; color: #94a3b8; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px;">Detection Window</div>
                          <div style="font-size: 20px; font-weight: 800; color: #0f172a; margin-top: 3px;">{ctx['window_minutes']} min</div>
                        </td>
                      </tr>
                    </table>
                  </td>
                  <td width="33%" style="padding: 0 5px;">
                    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #ffffff; border-radius: 6px; border: 1px solid #e2e8f0; padding: 10px 8px;">
                      <tr>
                        <td align="center">
                          <div style="font-size: 9px; color: #94a3b8; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px;">Severity</div>
                          <div style="font-size: 18px; font-weight: 800; color: {sev_color}; margin-top: 3px;">{ctx['severity_label']}</div>
                        </td>
                      </tr>
                    </table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- D. Alert Details (compact 2-column rows) -->
          <tr>
            <td style="padding: 0 22px 12px 22px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                {detail_rows_html}
              </table>
            </td>
          </tr>

          <!-- E. Recommended Response -->
          <tr>
            <td style="padding: 0 22px 12px 22px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f1f5f9; border-radius: 6px; border: 1px solid #e2e8f0;">
                <tr>
                  <td style="padding: 12px 16px;">
                    <div style="font-size: 10px; font-weight: 800; color: #64748b; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 4px;">Recommended Response</div>
                    <p style="font-size: 13px; color: #1e293b; line-height: 1.5; margin: 0;">Review the failed login attempts, identify the source IP, and determine whether the activity is authorized before taking remediation actions.</p>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- F. Investigation Button -->
          <tr>
            <td style="padding: 0 22px 12px 22px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td align="center">
                    <a href="{link_esc}" style="display: inline-block; padding: 13px 28px; background-color: #0f172a; color: #ffffff; text-decoration: none; border-radius: 6px; font-size: 13px; font-weight: 800;">Investigate Security Alert</a>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- G. Footer -->
          <tr>
            <td style="background-color: #0f172a; padding: 14px 22px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td style="font-size: 11px; color: #94a3b8; line-height: 1.5;">
                    <div style="font-size: 12px; font-weight: 700; color: #ffffff; margin-bottom: 2px;">Logs Manager — Mini SIEM</div>
                    <div style="color: #cbd5e1;">Automated Security Notification</div>
                    <div style="margin-top: 4px; color: #94a3b8;">This email was generated automatically by Logs Manager.</div>
                    <div style="margin-top: 6px; font-size: 9px; color: #64748b;">Ref: {alert_id_short} &nbsp;|&nbsp; Detected: {ctx['first_seen']}</div>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""
    return html_body


def build_alert_email_text(
    *,
    alert_id: str,
    rule: dict[str, Any],
    tenant: str,
    severity: str,
    group_by: str,
    group_value: str,
    count: int,
    window_minutes: int,
    first_seen: str,
    last_seen: str,
    link: str,
    source: Optional[str] = None,
) -> str:
    """Build a plain-text alternative for the security alert email."""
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
    lines = [
        "Logs Manager — Mini SIEM",
        "Security Operations Center",
        "=" * 50,
        "",
        f"Severity:    {ctx['severity_label']}",
        f"Alert ref:   {ctx['alert_ref']}",
        f"Rule:        {ctx['rule_name']}",
        f"Tenant:      {ctx['tenant']}",
        f"Group:       {ctx['group_label']} = {ctx['group_value']}",
        f"Events:      {ctx['count']} {ctx['count_label']}",
        f"Window:      {ctx['window_minutes']} minutes",
        f"First seen:  {ctx['first_seen']}",
        f"Last seen:   {ctx['last_seen']}",
    ]
    if ctx["source"]:
        lines.append(f"Log source:  {ctx['source']}")
    lines.extend([
        "",
        "Summary:",
        f"  {ctx['summary']}",
        "",
        "Recommended response:",
        "  Review the failed login attempts, identify the source IP, and determine whether the activity is authorized before taking remediation actions.",
        "",
        "Investigate:",
        f"  {link}",
        "",
        "-" * 50,
        "Logs Manager — Mini SIEM",
        "Automated Security Notification",
        "This email was generated automatically by the Logs Manager security monitoring system.",
    ])
    return "\n".join(lines)


def build_not_configured_email_html(
    *,
    alert_id: str,
    rule_name: str,
    severity: str,
    tenant: str,
    channel: str,
    reason: str,
) -> str:
    """Build an HTML email when a channel is not configured."""
    rule_esc = _escape(rule_name)
    tenant_esc = _escape(tenant)
    alert_id_esc = _escape(alert_id)
    channel_esc = _escape(channel)
    reason_esc = _escape(reason)
    sev_design = get_severity_design(severity)
    sev_color = sev_design["color"]
    sev_label = sev_design["label"]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Mini SIEM — Alert Not Configured</title>
</head>
<body style="margin: 0; padding: 0; background-color: #f3f4f6; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f3f4f6; padding: 24px 0;">
    <tr>
      <td align="center" style="padding: 0 16px;">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width: 640px; background-color: #ffffff; border: 1px solid #e5e7eb; border-radius: 8px; overflow: hidden;">
          <tr>
            <td style="background-color: #1e293b; padding: 24px 28px;">
              <span style="font-size: 22px; font-weight: 800; color: #ffffff;">Mini SIEM</span>
              <span style="display: inline-block; padding: 4px 10px; border-radius: 4px; background-color: #64748b; color: #ffffff; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.5px; float: right;">not configured</span>
            </td>
          </tr>
          <tr>
            <td style="padding: 28px 28px 12px 28px;">
              <h1 style="font-size: 20px; font-weight: 700; color: #0f172a; margin: 0 0 8px 0; line-height: 1.3;">Alert Not Configured: {rule_esc}</h1>
              <p style="font-size: 14px; color: #334155; line-height: 1.6; margin: 0;">The {channel_esc} notification channel for this alert could not be delivered because it is not configured.</p>
            </td>
          </tr>
          <tr>
            <td style="padding: 0 28px 28px 28px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f8fafc; border-radius: 6px;">
                <tr>
                  <td style="padding: 16px;">
                    <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #64748b;">Alert ID</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #0f172a; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;">{alert_id_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #64748b;">Rule</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #0f172a;">{rule_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #64748b;">Severity</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #0f172a; font-weight: 600;">{sev_label}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #64748b;">Tenant</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #0f172a;">{tenant_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #64748b;">Channel</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #0f172a;">{channel_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #64748b;">Reason</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #0f172a;">{reason_esc}</td>
                      </tr>
                    </table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding: 20px 28px 24px 28px; border-top: 1px solid #e2e8f0;">
              <p style="font-size: 11px; color: #94a3b8; margin: 0; text-align: center;">
                Mini SIEM — Automated Security Notification<br>
                Alert ID: {alert_id_esc}
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def build_not_configured_email_text(
    *,
    alert_id: str,
    rule_name: str,
    severity: str,
    tenant: str,
    channel: str,
    reason: str,
) -> str:
    """Build a plain-text alternative for a not-configured notification."""
    return (
        f"Mini SIEM — Alert Not Configured\n"
        f"{'=' * 40}\n"
        f"\n"
        f"Rule:        {rule_name}\n"
        f"Severity:    {severity.upper()}\n"
        f"Tenant:      {tenant}\n"
        f"Alert ID:    {alert_id}\n"
        f"Channel:     {channel}\n"
        f"Reason:      {reason}\n"
        f"\n"
        f"The {channel} notification channel for this alert could not be delivered because it is not configured.\n"
        f"Configure the {channel} credential and the pending delivery will be retried automatically.\n"
        f"No new alert will be generated for this retry.\n"
        f"\n"
        f"Mini SIEM — Automated Security Notification\n"
    )
