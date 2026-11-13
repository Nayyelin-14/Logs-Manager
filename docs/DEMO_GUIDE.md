# Log Manager — 30-Minute Demo Guide

A step-by-step demo script that matches the assignment acceptance checklist.
Total: ~30 minutes.

## Prerequisites

Docker path (recommended):

```bash
cp .env.example .env      # or: make env (also provisions a strong API key)
# edit .env: database/redis URLs, secrets, DOMAIN, and notification settings
make up                   # builds and starts Caddy, backend, ingest, worker, db, redis
make seed                 # idempotent: tenants, users, rules, sample events
```

Local development path (no Docker):

```bash
cd backend && cp .env.example .env   # if needed; configure DATABASE_URL/REDIS_URL
# For local alert links, set PUBLIC_APP_URL=http://localhost:5173 in backend/.env.
cd .. && make seed                   # seeds via backend/.env and the local venv
make worker                          # optional: dedicated worker process
```

`make seed` is safe to run repeatedly:

- creates/updates `demoa` and `demob` tenants;
- stores `sha256(INGEST_API_KEY)` on `demoa` so machine ingestion works;
- creates `admin`, `viewerA`, `viewerB` if missing;
- creates the brute-force, malware, and IAM sample rules;
- seeds one sample event per source (disable with `SEED_DEMO_EVENTS=false`);
- prints generated passwords and any newly generated API key **once**. Secrets
  are written only to git-ignored `.env` files.

Demo credentials (unless pinned through `SEED_*_PASSWORD`):

- Admin: `admin@demo.local`
- Viewer A: `viewerA@demo.local` (tenant `demoa`)
- Viewer B: `viewerB@demo.local` (tenant `demob`)
- API key: `INGEST_API_KEY` in the env file used by the stack

Set `SEED_ADMIN_PASSWORD`, `SEED_VIEWER_A_PASSWORD`, and
`SEED_VIEWER_B_PASSWORD` before seeding to pin the passwords.

Useful endpoints:

| Target | Docker (Caddy) | Local dev |
| --- | --- | --- |
| UI | `https://localhost/` | `http://localhost:5173/` |
| API | `https://localhost/api` or `http://localhost:4500/api` | `http://localhost:8000/api` |
| Syslog | `127.0.0.1:514` (default) | `127.0.0.1:5514` |

---

## 0. Architecture overview (5 min)

Open `docs/architecture.md` and walk through the Mermaid diagram:

```
Sources → Ingest (syslog, HTTP /ingest, file upload) →
Normalize →
PostgreSQL (JSONB + GIN) →
Search/Stats API →
React dashboard
                                    ↓
                           Alert worker (30s sweep) →
                           Alerts UI + email/webhook
```

Key points:

- 7 source types normalize to one schema; the original payload stays in `raw`.
- Tenant isolation is enforced server-side (VIEWER = own tenant only).
- Alert rules are stored data, evaluated on write and by the 30-second worker
  sweep (set `WORKER_EMBEDDED=true` in local dev, or run `make worker`).
- Retention defaults to 7 days, based on `ingested_at`.

---

## 1. Live ingest: syslog / HTTP / file upload (6 min)

Set the API key once:

```bash
# Docker
export LMS_API=http://localhost:4500/api
export INGEST_API_KEY="$(grep '^INGEST_API_KEY=' .env | cut -d= -f2-)"

# Local dev
export LMS_API=http://localhost:8000/api
export INGEST_API_KEY="$(grep '^INGEST_API_KEY=' backend/.env | cut -d= -f2-)"
```

### 1a. Native syslog (UDP + TCP)

The dedicated `ingest` container always listens on **5514** internally. The
host port is `${SYSLOG_HOST_PORT}` (default `514`). On Docker Desktop/WSL2, or
when host port 514 is busy, set `SYSLOG_HOST_PORT=5514`.

```bash
# UDP — firewall sample
logger --udp --server 127.0.0.1 --port 514 \
  '<134>Aug 20 12:44:56 fw01 vendor=demo product=ngfw action=deny \
  src=10.0.1.10 dst=8.8.8.8 spt=5353 dpt=53 proto=udp \
  msg="DNS blocked" policy=Block-DNS'

# TCP — router sample
echo '<190>Aug 20 13:01:02 r1 if=ge-0/0/1 event=link-down \
mac=aa:bb:cc:dd:ee:ff reason=carrier-loss' | nc 127.0.0.1 514
```

Local dev uses the backend listener on 5514:

```bash
SYSLOG_PORT=5514 ./samples/send_syslog.sh udp samples/syslog_firewall.log
SYSLOG_PORT=5514 ./samples/send_syslog.sh tcp samples/syslog_network.log
```

Wait ~10 seconds and confirm the firewall/network events in **Event Stream**.

Hosted SaaS has no native listener; post the same lines over HTTPS:

```bash
SYSLOG_HTTP_URL=https://<project>.vercel.app/api/ingest/syslog \
  INGEST_API_KEY="$INGEST_API_KEY" \
  ./samples/send_syslog_http.sh samples/syslog_firewall.log
```

### 1b. HTTP `POST /ingest`

```bash
curl -sS -X POST "$LMS_API/ingest" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $INGEST_API_KEY" \
  -d '{
    "tenant": "demoa",
    "source": "api",
    "event_type": "app_login_failed",
    "user": "alice",
    "ip": "203.0.113.7",
    "reason": "wrong_password",
    "severity": 5,
    "@timestamp": "2026-11-05T10:00:00Z"
  }'
```

`app_login_failed` is normalized to `action=login`, `outcome=failure` even when
the producer omits `action`. That is what makes API login failures count toward
repeated-failure rules.

### 1c. File upload (AWS / M365 / AD)

```bash
curl -sS -X POST "$LMS_API/ingest/file" \
  -H "X-API-Key: $INGEST_API_KEY" \
  -F "file=@samples/aws_cloudtrail.json" -F "source=aws"

curl -sS -X POST "$LMS_API/ingest/file" \
  -H "X-API-Key: $INGEST_API_KEY" \
  -F "file=@samples/m365_audit.json" -F "source=m365"

curl -sS -X POST "$LMS_API/ingest/file" \
  -H "X-API-Key: $INGEST_API_KEY" \
  -F "file=@samples/ad_4625.json" -F "source=ad"
```

Verify normalized fields in the UI (event type, source IP, user, cloud fields).

---

## 2. Raw vs normalized (3 min)

Fetch a session cookie and one event:

```bash
curl -c /tmp/cookies -X POST "$LMS_API/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@demo.local","password":"<admin-password>"}'

curl -s -b /tmp/cookies "$LMS_API/events?limit=1"
```

The response shows normalized fields (`ts`, `tenant`, `source`, `event_type`,
`severity`, `action`, `outcome`, `src_ip`, `user`, `description`, …) plus the
preserved `raw` payload. A tenant VIEWER or tenant-bound ADMIN receives a
filtered or 403 response for another tenant, while a platform ADMIN (tenant
`NULL`) can read all tenants.

---

## 3. Search and dashboard (5 min)

Dashboard:

- KPI cards: total events, failed logins, open alerts, active sources
- Timeline stacked by source
- Top source IPs, top users, top event types, source distribution

Filters:

- Time range: 15m, 1h, 24h, 7d, custom
- Tenant: platform admin can pick “All” or one tenant; viewers are locked to
  their own tenant
- Source multi-select, severity, user, source IP, free-text search

Every filter change re-queries all widgets. The Event Stream metrics reflect the
currently loaded page, not the whole result set.

---

## 4. Brute-force simulator → alert → notifications (5 min)

```bash
make demo
```

`make demo` picks the right API port and env file automatically:

- Compose stack up: `http://localhost:4500`, key from root `.env`
- Local dev: `http://localhost:8000`, key from `backend/.env`

Under the hood:

```bash
python3 samples/simulator.py --rate 20 --duration 15 --scenario bruteforce \
  --tenants demoa \
  --url http://localhost:4500 \
  --api-key "$INGEST_API_KEY" \
  --syslog-host 127.0.0.1 --syslog-port 514
```

This generates failed AD logons and `app_login_failed` API events from one IP.
Observe:

- The seeded “Brute force: repeated failed logins” rule fires (5 failures /
  5 min per `src_ip`, all tenants).
- Alert Triage shows an open, high-severity alert with the source IP and count.
- The alert detail shows per-channel notification status.
- Re-running immediately does not duplicate the alert during the 15-minute
  cooldown.

If you need to prove the background sweep rather than on-write evaluation,
ingest events **before** creating the rule, wait up to 35 seconds, then refresh
Alert Triage.

---

## 5. RBAC: viewer A vs viewer B (3 min)

1. Log in as `viewerA@demo.local` — only `demoa` data is visible.
2. Log in as `viewerB@demo.local` — only `demob` data is visible.
3. As viewer A, try to read another tenant:

```bash
curl -b /tmp/viewerA-cookies "$LMS_API/get-alerts?tenant=demob&limit=5"
```

The response is still scoped to `demoa`; a tenant VIEWER never receives another
tenant’s rows. Custom `X-Tenant` headers are ignored for reads.

4. As viewer A, try to create a rule:

```bash
curl -b /tmp/viewerA-cookies -X POST "$LMS_API/create-alertRule" \
  -H "Content-Type: application/json" \
  -H "X-XSRF-TOKEN: <csrf-cookie-value>" \
  -d '{"name":"test","tenant":"demoa","severity":"low","conditions":[{"type":"event_type","value":"test"}]}'
```

Expect `403` (admin-only).

---

## 6. Public HTTPS URL (3 min)

SaaS: Vercel/Render manage TLS.

```bash
curl -sSI https://<project>.vercel.app/
curl -s -o /dev/null -w '%{http_code}\n' https://<project>.vercel.app/api/get-logs
```

Self-hosted appliance with a domain: set `DOMAIN`, `CADDY_EMAIL`, and
`CADDY_BIND_IP` in `.env`, then `make up`. Caddy obtains the certificate once
DNS points at the host. Without a domain, Caddy uses an internal certificate and
the browser shows a warning.

---

## 7. Retention (3 min)

```bash
grep RETENTION_DAYS .env       # default 7
make maintenance               # purge once
```

The worker also runs retention at startup and hourly. Events older than
`RETENTION_DAYS` (by `ingested_at`) are deleted.

---

## Demo credentials hand-off

Share credentials through a secure channel — never commit them:

- Admin: `admin@demo.local` / seed password
- Viewer A: `viewerA@demo.local` / seed password (`demoa`)
- Viewer B: `viewerB@demo.local` / seed password (`demob`)
- API key: `INGEST_API_KEY` (printed once if newly generated)
