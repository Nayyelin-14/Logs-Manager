# Render SaaS Deployment Preparation

## Important

**Do NOT deploy without user approval.** This document only prepares the
configuration. Preserve all existing production credentials.

## Environment Variables for Render Dashboard

The following variables must be set in the Render dashboard for `nayyelin-logs-api`:

### Preserve as-is (do NOT regenerate)

| Key | Source | Notes |
|-----|--------|-------|
| `DATABASE_URL` | Existing | Neon production — keep `sync: false` |
| `REDIS_URL` | Existing | Upstash production — keep `sync: false` |
| `ACCESS_TOKEN_SECRET` | Existing | `generateValue: true` — do not change |
| `REFRESH_TOKEN_SECRET` | Existing | `generateValue: true` — do not change |
| `INGEST_API_KEY` | Existing | Keep `sync: false` — do not change |

### Update (change existing values)

| Key | New Value | Notes |
|-----|-----------|-------|
| `DEPLOYMENT_MODE` | `saas` | **Add** — identifies deployment mode in email/Discord subjects |
| `EMAIL_PROVIDER` | `gmail` | **Change** from `resend` |

### Add (new variables, `sync: false`)

| Key | Source | Notes |
|-----|--------|-------|
| `GMAIL_CLIENT_ID` | `backend/config/gmail_credentials.json` | OAuth client ID |
| `GMAIL_CLIENT_SECRET` | `backend/config/gmail_credentials.json` | OAuth client secret |
| `GMAIL_REFRESH_TOKEN` | `backend/config/gmail_token.json` | OAuth refresh token |
| `GMAIL_SENDER_EMAIL` | Config | `yelinnay4@gmail.com` |
| `ALERT_EMAIL_FROM` | Already exists | Set in Render dashboard |
| `ALERT_WEBHOOK_URL` | Already exists | Discord webhook URL |

### Keep (no change needed)

| Key | Current Value |
|-----|--------------|
| `APP_ENV` | `production` |
| `SAAS_MODE` | `"true"` |
| `DATABASE_POOL` | `"null"` |
| `COOKIE_SECURE` | `"true"` |
| `COOKIE_SAME_SITE` | `lax` |
| `WORKER_EMBEDDED` | `"true"` |
| `SYSLOG_ENABLED` | `"false"` |
| `SMTP_ENABLED` | `"false"` |
| `OTP_EMAIL_ENABLED` | `"false"` |
| `EMAIL_ENABLED` | `"true"` |
| `PUBLIC_APP_URL` | `https://logs-manager.vercel.app` |
| `RESEND_API_KEY` | Keep (optional, unused when Gmail is provider) |
| `RETENTION_DAYS` | `"7"` |
| `RETENTION_INTERVAL_MINUTES` | `"60"` |
| `RETENTION_RUN_ON_STARTUP` | `"true"` |
| `ALERT_SWEEP_INTERVAL` | `"60"` |
| `CORS_ORIGINS` | `["https://logs-manager.vercel.app"]` |
| `ALLOWED_HOSTS` | `["*.onrender.com","*.vercel.app","localhost","127.0.0.1"]` |

## render.yaml Changes

Applied to `render.yaml`:
1. Added `DEPLOYMENT_MODE: saas`
2. Changed `EMAIL_PROVIDER` from `resend` to `gmail`
3. Added `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `GMAIL_SENDER_EMAIL` (all `sync: false`)

## SaaS Syslog Forwarding Test

Render does not expose UDP/TCP ports, so native Syslog listeners cannot run. Syslog
forwarding via HTTPS requires an external forwarder. After deploy:

1. Configure an external Syslog forwarder (e.g., rsyslog, syslog-ng, or Fluentd)
   to forward logs to `https://nayyelin-logs-api.onrender.com/api/ingest/syslog`
2. Send a test Syslog message through the forwarder
3. Verify the event appears in the dashboard via `GET /api/events`
4. Confirm the `source` field is set correctly (e.g., `firewall`, `network`)

## OAuth 7-Day Refresh Token

If Gmail is still in "Testing" publishing status, refresh tokens expire after 7 days.
Before deploying to SaaS:

### Exact OAuth Publishing Steps

1. Go to Google Cloud Console → APIs & Services → OAuth consent screen
2. Change Publishing status from "Testing" to "In production"
   - Click "Publish app" button
   - Confirm the publication
3. After publishing, re-authorize to get a new long-lived refresh token:
   ```bash
   cd /home/nay/projects/logs/Logs-Manager/backend
   # Do NOT delete config/gmail_token.json before obtaining a replacement
   .venv/bin/python3 scripts/gmail_authorize.py
   ```
   - Visit the authorization URL in your browser
   - Complete the consent flow
   - New refresh token saved to `config/gmail_token.json`
4. Update `GMAIL_REFRESH_TOKEN` in Render dashboard with the new token
5. Do NOT delete the current working token before obtaining a replacement

**Note:** Tokens issued while in Testing mode keep their 7-day expiry even after switching to production. You must re-authorize to get a long-lived token.

**No broader Gmail permissions needed** — `gmail.send` scope is sufficient and already configured.

## Deploy Steps (after user approval)

1. Set all environment variables in Render dashboard
2. Trigger deploy from Render dashboard or `git push`
3. Verify `/health` endpoint returns `{"status":"ok","database":"connected"}`
4. Verify Gmail notification delivery via test alert
5. Verify Discord webhook delivery
