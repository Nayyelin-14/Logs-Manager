"""Professional HTML and plain-text email templates for Mini SIEM security alerts.

These templates are used by the alerting notifier to send Resend email
notifications. All untrusted event content is HTML-escaped to prevent
injection. Templates are responsive and readable on mobile devices.
"""

from __future__ import annotations

import html
from typing import Any, Optional


def _escape(value: Any) -> str:
    """Safely HTML-escape an arbitrary value."""
    return html.escape(str(value) if value is not None else "")


def _severity_label(severity: str) -> str:
    """Return a human-readable severity label."""
    labels = {
        "low": "Low",
        "medium": "Medium",
        "high": "High",
        "critical": "Critical",
    }
    return labels.get(str(severity).lower(), str(severity).capitalize())


def _severity_color(severity: str) -> str:
    """Return a hex color for the severity badge."""
    colors = {
        "low": "#22c55e",
        "medium": "#eab308",
        "high": "#f97316",
        "critical": "#dc2626",
    }
    return colors.get(str(severity).lower(), "#6b7280")


def build_alert_email_html(
    *,
    alert_id: str,
    rule_name: str,
    severity: str,
    tenant: str,
    description: str,
    group_by: str,
    group_value: str,
    count: int,
    window_minutes: int,
    first_seen: str,
    last_seen: str,
    link: str,
) -> str:
    """Build a professional HTML email for a security alert.

    All values are taken from actual alert data and HTML-escaped. The template
    includes a severity badge, a structured details table, an explanation of
    why the alert fired, and recommended investigation steps.
    """
    sev = _escape(severity)
    sev_label = _severity_label(severity)
    sev_color = _severity_color(severity)
    rule = _escape(rule_name)
    tenant_esc = _escape(tenant)
    desc_esc = _escape(description)
    group_by_esc = _escape(group_by)
    group_value_esc = _escape(group_value)
    first_seen_esc = _escape(first_seen or "unknown")
    last_seen_esc = _escape(last_seen or "unknown")
    alert_id_esc = _escape(alert_id)
    link_esc = _escape(link or "#")

    # Recommended actions based on rule type / group_by field.
    if "login" in rule_name.lower() or group_by == "src_ip":
        investigation = (
            "<li>Review the affected account for compromise.</li>"
            "<li>Check related source IP activity across all logs.</li>"
            "<li>Confirm whether the activity is expected (for example, a known admin).</li>"
            "<li>If suspicious, isolate the source IP and force a password reset.</li>"
        )
    elif "user" in group_by.lower():
        investigation = (
            "<li>Review the affected user account for suspicious activity.</li>"
            "<li>Check the user's recent login locations and times.</li>"
            "<li>Confirm whether the activity matches the user's normal behavior.</li>"
            "<li>If suspicious, disable the account pending investigation.</li>"
        )
    else:
        investigation = (
            "<li>Review the affected resource identified by the group value.</li>"
            "<li>Check related events from the same source within the time window.</li>"
            "<li>Confirm whether the activity is expected.</li>"
            "<li>If suspicious, investigate further and document findings.</li>"
        )

    html_body = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Mini SIEM — Security Alert</title>
</head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; margin: 0; padding: 0; background-color: #f3f4f6;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f3f4f6; padding: 24px 0;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width: 600px; background-color: #ffffff; border-radius: 8px; border: 1px solid #e5e7eb;">
          <!-- Header -->
          <tr>
            <td style="padding: 24px 24px 0 24px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td style="font-size: 20px; font-weight: 700; color: #111827;">Mini SIEM</td>
                  <td align="right" style="padding-left: 12px;">
                    <span style="display: inline-block; padding: 2px 8px; border-radius: 4px; background-color: {sev_color}; color: #ffffff; font-size: 12px; font-weight: 600; text-transform: uppercase;">{sev_label}</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Title -->
          <tr>
            <td style="padding: 20px 24px 4px 24px;">
              <h1 style="font-size: 18px; font-weight: 600; color: #111827; margin: 0;">Security Alert: {rule}</h1>
            </td>
          </tr>

          <!-- Description -->
          <tr>
            <td style="padding: 0 24px 16px 24px;">
              <p style="font-size: 14px; color: #374151; line-height: 1.5; margin: 0;">{desc_esc}</p>
            </td>
          </tr>

          <!-- Details table -->
          <tr>
            <td style="padding: 0 24px 24px 24px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f9fafb; border-radius: 6px;">
                <tr>
                  <td style="padding: 16px;">
                    <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280; width: 30%;">Alert ID</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;">{alert_id_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Rule</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827;">{rule}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Severity</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827; font-weight: 600;">{sev_label}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Tenant</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827;">{tenant_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">{group_by_esc}</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827;">{group_value_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Event count</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827;">{count}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Window</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827;">{window_minutes} minutes</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">First seen</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827;">{first_seen_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0 0 0; font-size: 13px; color: #6b7280;">Last seen</td>
                        <td style="padding: 6px 0 0 0; font-size: 14px; color: #111827;">{last_seen_esc}</td>
                      </tr>
                    </table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Why this alert fired -->
          <tr>
            <td style="padding: 0 24px 12px 24px;">
              <h2 style="font-size: 15px; font-weight: 600; color: #111827; margin: 0 0 8px 0;">Why this alert was triggered</h2>
              <p style="font-size: 13px; color: #374151; line-height: 1.5; margin: 0;">{desc_esc}</p>
            </td>
          </tr>

          <!-- Recommended investigation -->
          <tr>
            <td style="padding: 0 24px 24px 24px;">
              <h2 style="font-size: 15px; font-weight: 600; color: #111827; margin: 0 0 8px 0;">Recommended investigation</h2>
              <ul style="font-size: 13px; color: #374151; line-height: 1.6; margin: 0; padding-left: 18px;">
                {investigation}
              </ul>
            </td>
          </tr>

          <!-- View alert link -->
          <tr>
            <td style="padding: 0 24px 24px 24px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td align="center">
                    <a href="{link_esc}" style="display: inline-block; padding: 10px 20px; background-color: #2563eb; color: #ffffff; text-decoration: none; border-radius: 6px; font-size: 14px; font-weight: 600;">View Alert in Mini SIEM</a>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="padding: 20px 24px 24px 24px; border-top: 1px solid #e5e7eb;">
              <p style="font-size: 11px; color: #9ca3af; margin: 0; text-align: center;">
                Mini SIEM — Automated Security Notification<br>
                Alert ID: {alert_id_esc} | Detected: {first_seen_esc}
              </p>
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
    rule_name: str,
    severity: str,
    tenant: str,
    description: str,
    group_by: str,
    group_value: str,
    count: int,
    window_minutes: int,
    first_seen: str,
    last_seen: str,
    link: str,
) -> str:
    """Build a plain-text alternative for the security alert email."""
    lines = [
        "Mini SIEM — Security Alert",
        "=" * 40,
        "",
        f"Rule:        {rule_name}",
        f"Severity:    {severity.upper()}",
        f"Tenant:      {tenant}",
        f"Alert ID:    {alert_id}",
        f"Group:       {group_by} = {group_value}",
        f"Events:      {count}",
        f"Window:      {window_minutes} minutes",
        f"First seen:  {first_seen or 'unknown'}",
        f"Last seen:   {last_seen or 'unknown'}",
        "",
        "Description:",
        f"  {description}",
        "",
        "Recommended investigation:",
    ]
    if "login" in rule_name.lower() or group_by == "src_ip":
        lines.extend([
            "  - Review the affected account for compromise.",
            "  - Check related source IP activity across all logs.",
            "  - Confirm whether the activity is expected.",
            "  - If suspicious, isolate the source IP and force a password reset.",
        ])
    elif "user" in group_by.lower():
        lines.extend([
            "  - Review the affected user account for suspicious activity.",
            "  - Check the user's recent login locations and times.",
            "  - Confirm whether the activity matches the user's normal behavior.",
            "  - If suspicious, disable the account pending investigation.",
        ])
    else:
        lines.extend([
            "  - Review the affected resource identified by the group value.",
            "  - Check related events from the same source within the time window.",
            "  - Confirm whether the activity is expected.",
            "  - If suspicious, investigate further and document findings.",
        ])
    if link:
        lines.extend(["", f"View alert: {link}"])
    lines.extend([
        "",
        "Mini SIEM — Automated Security Notification",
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
    sev_color = _severity_color(severity)
    sev_label = _severity_label(severity)

    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Mini SIEM — Alert Not Configured</title>
</head>
<body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; margin: 0; padding: 0; background-color: #f3f4f6;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f3f4f6; padding: 24px 0;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width: 600px; background-color: #ffffff; border-radius: 8px; border: 1px solid #e5e7eb;">
          <tr>
            <td style="padding: 24px 24px 0 24px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td style="font-size: 20px; font-weight: 700; color: #111827;">Mini SIEM</td>
                  <td align="right" style="padding-left: 12px;">
                    <span style="display: inline-block; padding: 2px 8px; border-radius: 4px; background-color: #6b7280; color: #ffffff; font-size: 12px; font-weight: 600; text-transform: uppercase;">not configured</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding: 20px 24px 4px 24px;">
              <h1 style="font-size: 18px; font-weight: 600; color: #111827; margin: 0;">Alert Not Configured: {rule_esc}</h1>
            </td>
          </tr>
          <tr>
            <td style="padding: 0 24px 16px 24px;">
              <p style="font-size: 14px; color: #374151; line-height: 1.5; margin: 0;">The {channel_esc} notification channel for this alert could not be delivered because it is not configured.</p>
            </td>
          </tr>
          <tr>
            <td style="padding: 0 24px 24px 24px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #f9fafb; border-radius: 6px;">
                <tr>
                  <td style="padding: 16px;">
                    <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Alert ID</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;">{alert_id_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Rule</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827;">{rule_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Severity</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827; font-weight: 600;">{_escape(severity).upper()}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Tenant</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827;">{tenant_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Channel</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827;">{channel_esc}</td>
                      </tr>
                      <tr>
                        <td style="padding: 6px 0; font-size: 13px; color: #6b7280;">Reason</td>
                        <td style="padding: 6px 0; font-size: 14px; color: #111827;">{reason_esc}</td>
                      </tr>
                    </table>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding: 0 24px 24px 24px;">
              <p style="font-size: 13px; color: #374151; line-height: 1.5; margin: 0;">
                Configure the {channel_esc} credential and the pending delivery will be retried automatically.
                No new alert will be generated for this retry.
              </p>
            </td>
          </tr>
          <tr>
            <td style="padding: 20px 24px 24px 24px; border-top: 1px solid #e5e7eb;">
              <p style="font-size: 11px; color: #9ca3af; margin: 0; text-align: center;">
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
