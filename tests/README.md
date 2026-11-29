# Tests

The backend pytest suite lives in [backend/tests](../backend/tests). It covers
login, ingestion, Syslog parsing, tenant isolation, dashboard aggregation,
alert rules, and service health. The top-level directory contains the
[appliance smoke script](smoke.sh).

## Backend suite

From the repository root, start the disposable PostgreSQL and Redis services,
then run pytest:

```bash
make test-deps
make test
```

## Focused checks without services

From the repository root, run the login-handler and Syslog-parser tests in
isolation:

```bash
REDIS_URL=memory:// PYTHONPATH=backend backend/.venv/bin/python -m pytest --noconftest \
  backend/tests/test_login_password.py backend/tests/test_syslog_message.py
```

Run the frontend timeline and API-base tests with Node 24:

```bash
cd frontend
node --test scripts/dashboardTimeline.test.mjs scripts/apiBase.test.mjs
```
