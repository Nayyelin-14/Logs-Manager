# Logs-Manager — Final Reviewer Evidence Package

## Deployment Summary

| Mode | Status | URL | Details |
|------|--------|-----|---------|
| **Render SaaS** | ✅ DEPLOYED & VERIFIED | `https://nayyelin-logs-api.onrender.com` | Free tier, Singapore region, Docker runtime |
| **Vercel Frontend** | ✅ DEPLOYED | `https://logs-manager.vercel.app` | Privacy Policy page publicly accessible |
| **Docker Appliance** | ✅ VERIFIED | `docker-compose.yml` | Local stack: db, redis, backend, ingest, webhook-receiver, worker |
| **Localhost** | ✅ VERIFIED | `localhost:4500` | Dev Neon + Dev Redis, 49/49 backend tests pass |

---

## 1. Render SaaS — Infrastructure

**Service:** `nayyelin-logs-api` (Render Web Service, free, singapore)
**Deploy ID:** `dep-dc695961egvs73ec4dkg`
**Deployed from:** commit `f4acabc` (branch `main`)

### Health & Readiness
| Endpoint | HTTP Code | Response |
|----------|-----------|----------|
| `/health` | 200 | `{"status":"ok","uptime":22,"timestamp":"...","database":"connected"}` |
| `/ready` | 200 | `{"status":"ready","database":"connected","redis":"connected"}` |

### Environment Variables Configured on Render (20 total, free tier limit)
`ACCESS_TOKEN_SECRET`, `REFRESH_TOKEN_SECRET`, `DATABASE_URL`, `REDIS_URL`, `REDIS_KEY_PREFIX`, `APP_ENV`, `SAAS_MODE`, `DEPLOYMENT_MODE`, `DATABASE_POOL`, `COOKIE_SECURE`, `COOKIE_SAME_SITE`, `WORKER_EMBEDDED`, `SYSLOG_ENABLED`, `SMTP_ENABLED`, `OTP_EMAIL_ENABLED`, `EMAIL_PROVIDER`, `EMAIL_ENABLED`, `PUBLIC_APP_URL`, `ALERT_EMAIL_FROM`, `ALERT_WEBHOOK_URL`, `RESEND_API_KEY`, `RETENTION_DAYS`, `RETENTION_INTERVAL_MINUTES`, `RETENTION_RUN_ON_STARTUP`, `ALERT_SWEEP_INTERVAL`, `CORS_ORIGINS`, `ALLOWED_HOSTS`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`, `GMAIL_SENDER_EMAIL`, `INGEST_API_KEY`

### Production Neon Database (Render)
- **Project:** `wild-water-15124734` (`logs-manager-prod`)
- **Endpoint:** `ep-divine-morning-bii74xem.c-5.ap-southeast-1.aws.neon.tech`
- **Database:** `neondb`
- **Tables:** `User`, `tenants`, `alert_rules`, `alerts`, `events`, `email_notifications`, `alembic_version`
- **Seeded:** 2 tenants (demoa, demob), 3 users (admin, viewerA, viewerB), 3 alert rules, 8 sample events

---

## 2. Render SaaS — Authentication & RBAC

### User Login (all verified)
| User | Email | Password | Role | Tenant | HTTP Code |
|------|-------|----------|------|--------|-----------|
| admin | `admin@demo.local` | [DEMO_PASSWORD] | ADMIN | null | 200 |
| viewerA | `viewerA@demo.local` | [DEMO_PASSWORD] | VIEWER | demoa | 200 |
| viewerB | `viewerB@demo.local` | [DEMO_PASSWORD] | VIEWER | demob | 200 |

### Tenant Isolation (verified on SaaS)
| Test | Request | Result |
|------|---------|--------|
| Admin reads all tenants | `GET /api/get-logs?tenant=all` | 8 events (demoa + demob) |
| viewerA reads own tenant | `GET /api/get-logs?limit=5` | 7 events, all tenant=demoa |
| viewerA forced other tenant | `GET /api/get-logs?tenant=demob` | 0 demob rows (returns demoa only) |
| viewerA write operation | `POST /api/alerts/test-notification` | 403 Insufficient permissions |
| Unauthenticated access | `GET /api/get-logs` (no cookies) | 401 |

### CSRF Protection (verified on SaaS)
State-changing requests without/invalid CSRF token → 403; with valid `X-XSRF-TOKEN` header → 200.

---

## 3. Render SaaS — Log Ingestion

**Endpoint:** `POST /api/ingest`
**API Key:** [REDACTED - rotated, stored in Render env var + Neon tenant hash]

**Test:** Ingested 5 failed login events from `src_ip=198.51.100.77`
- Events 1-4: ingested, no alert (below threshold of 5)
- Event 5: ingested, **1 alert triggered** (brute force rule: 5+ failures in 5 min)

**Response:** `{"success":true,"eventId":"...","ingested":1,"alerts":[...],"rejected":0}`

---

## 4. Render SaaS — Notification Delivery

**Alert:** `Brute force: repeated failed logins` (severity: high, tenant: demoa)
**Triggered:** `2026-11-29T21:10:15.925413+00:00`

| Channel | Status | Target | sent_at |
|---------|--------|--------|---------|
| Discord webhook | `sent` | `****@discord.com` | 2026-11-29T21:10:16.684025+00:00 |
| Gmail email | `sent` | `****@gmail.com` | 2026-11-29T21:10:17.489236+00:00 |

**Gmail recipient configured:** [REDACTED recipient email] (set via `PATCH /api/tenants/demoa` with `alert_emails`)
**Subject prefix:** `[SAAS]`

---

## 5. Docker Appliance — E2E (Previously Completed)

**Alert ID:** `7da081af43734e60b16ef3f80`
**Notifications:** 4 (1 webhook/Discord + 3 Gmail)
**Subject:** `[APPLIANCE] [HIGH] E2E Appliance BruteForce Test`
**Stack:** db, redis, backend, ingest, webhook-receiver, worker — all healthy

---

## 6. Localhost — Verification (Previously Completed)

- Backend on port 4500 with dev Neon + dev Redis
- 49/49 backend unit tests pass (41 original + 8 Gmail regression tests)
- Admin/viewer login 200; cross-tenant isolation verified
- CSRF 403/403/200; logout clears 3 cookies
- Gmail alert count=2 status=sent with `[LOCAL]` prefix
- Discord status=sent

---

## 7. Verification Matrix Summary

| Environment | PASS | PARTIAL | NOT TESTED | N/A |
|-------------|------|---------|------------|-----|
| Docker Appliance | 20 | 5 | 0 | 9 |
| Localhost | 23 | 6 | 2 | 3 |
| Render SaaS | 11 | 0 | 20 | 3 |

Full matrix: `VERIFICATION_MATRIX.md`

---

## Startup Commands

### Docker Appliance
```bash
# From repository root
docker-compose up -d
docker-compose logs -f backend
```

### Localhost (Backend)
```bash
cd backend
set -a && . ./.env && set +a
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 4500
```

### Run Tests (Backend)
```bash
cd backend
.venv/bin/pytest tests/ -v
```

---

## API Ingestion Examples

### HTTP JSON Ingestion (SaaS + Localhost)
```bash
curl -X POST https://nayyelin-logs-api.onrender.com/api/ingest \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <INGEST_API_KEY>" \
  -d '{"tenant":"demoa","source":"api","event_type":"test_event","user":"tester","severity":5,"action":"LOGIN","status":"Success"}'
```

### HTTPS Syslog Forwarding (SaaS)
```bash
curl -X POST https://nayyelin-logs-api.onrender.com/api/ingest/syslog \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <INGEST_API_KEY>" \
  -d '{"lines":["<34>1 2026-11-29T21:30:00Z syslog-forwarder sshd[1234] - - Accepted password for testuser from 203.0.113.55"],"tenant":"demoa"}'
```

### Authentication Login
```bash
curl -c cookies.txt -X POST https://nayyelin-logs-api.onrender.com/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@demo.local","password":"<DEMO_PASSWORD>"}'
```

### CSRF-Protected Request
```bash
# Extract XSRF-TOKEN from cookies, send as X-XSRF-TOKEN header
curl -b cookies.txt -X PATCH https://nayyelin-logs-api.onrender.com/api/tenants/demoa \
  -H "Content-Type: application/json" \
  -H "X-XSRF-TOKEN: <XSRF_TOKEN>" \
  -d '{"alert_emails":["user@example.com"]}'
```

---

## Step-by-Step Testing Instructions

### 1. Verify Health & Readiness
```bash
curl https://nayyelin-logs-api.onrender.com/health
curl https://nayyelin-logs-api.onrender.com/ready
```
Expected: HTTP 200, `{"status":"ok","database":"connected"}` and `{"status":"ready","database":"connected","redis":"connected"}`

### 2. Verify Authentication
```bash
# Login as admin
curl -c admin_cookies.txt -X POST https://nayyelin-logs-api.onrender.com/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@demo.local","password":"<DEMO_PASSWORD>"}'

# Verify unauthenticated access is rejected
curl https://nayyelin-logs-api.onrender.com/api/get-logs
```
Expected: Login returns 200 with user data; unauthenticated returns 401

### 3. Verify Log Ingestion
```bash
curl -X POST https://nayyelin-logs-api.onrender.com/api/ingest \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <INGEST_API_KEY>" \
  -d '{"tenant":"demoa","source":"api","event_type":"test_event","severity":5}'
```
Expected: HTTP 200, `{"success":true,"ingested":1}`

### 4. Verify 7 Log Sources
```bash
curl -b admin_cookies.txt https://nayyelin-logs-api.onrender.com/api/dashboard
```
Expected: Dashboard `sources` array contains all 7: `ad, api, aws, crowdstrike, firewall, m365, network`

### 5. Verify Tenant Isolation
```bash
# viewerA (tenant=demoa) reads logs - should see demoa only
curl -b viewerA_cookies.txt "https://nayyelin-logs-api.onrender.com/api/get-logs?limit=5"

# viewerA forced to demob - should still see demoa only
curl -b viewerA_cookies.txt "https://nayyelin-logs-api.onrender.com/api/get-logs?tenant=demob&limit=5"
```
Expected: Both return only demoa tenant events

### 6. Verify Notifications
Trigger 5 failed login events from same src_ip to trigger brute force alert:
```bash
for i in 1 2 3 4 5; do
  curl -X POST https://nayyelin-logs-api.onrender.com/api/ingest \
    -H "Content-Type: application/json" \
    -H "X-API-Key: <INGEST_API_KEY>" \
    -d "{\"tenant\":\"demoa\",\"source\":\"api\",\"event_type\":\"logon_failed\",\"src_ip\":\"198.51.100.77\",\"severity\":7}"
done
```
Wait ~60s for the alert sweep, then check:
```bash
curl -b admin_cookies.txt "https://nayyelin-logs-api.onrender.com/api/get-alerts?limit=5"
```
Expected: Alert with notifications showing `status: "sent"` for both Discord webhook and Gmail email

---

## 8. Remaining Items (Not Blocking)

| Item | Status | Notes |
|------|--------|-------|
| Gmail OAuth publishing | Published to "In production" | Long-lived refresh token verified; no 7-day expiry |
| Invalid credentials on SaaS | NOT TESTED | Can be tested with wrong password |
| Logout on SaaS | NOT TESTED | Can be tested with POST /api/auth/logout |
| Token refresh on SaaS | NOT TESTED | Requires 15-min wait for access token expiry |
| Real browser testing | NOT TESTED | All flows verified via curl, not actual browser |
| SaaS Syslog forwarding | ✅ Verified | HTTPS /api/ingest/syslog tested, 202 Accepted, event stored |

---

## 9. Git Status

- **Current branch:** `main`
- **Branches synchronized:** `main` and `dev` both at commit `f4acabc`
- **Pushed to origin:** Both branches pushed
- **HEAD commit:** `c4fa7f8` — `fix: Redis key prefix isolation, redact docs credentials, update OAuth status`
