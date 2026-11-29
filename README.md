# Logs Manager — Mini SIEM (FastAPI + React + PostgreSQL)

A log management and security monitoring platform.

## Live Demo

| Service | URL |
|---|---|
| Frontend | https://logs-manager.vercel.app |
| Backend API | https://nayyelin-logs-api.onrender.com |
| Health check | https://nayyelin-logs-api.onrender.com/health |

## Quick Start (Docker)

```bash
git clone <repo-url> Logs-Manager
cd Logs-Manager
cp .env.example .env      # or: make env (also provisions a strong INGEST_API_KEY)
# Edit .env if your host needs different ports or credentials.
make up                   # builds and starts backend, worker, ingest, db, redis, Caddy
make seed                 # idempotent demo tenants/users/rules/sample events
```

`make seed` prints newly generated demo passwords and the `demoa` ingestion key
once. The same key is stored as `sha256(key)` on the `demoa` tenant, so the
`/ingest` examples work immediately. Re-running `make seed` is safe: existing
rows are reused and unchanged secrets are not rotated.

Open `https://localhost/` (Caddy). The API is also exposed at
`http://localhost:4500/api`. See `docs/DEMO_GUIDE.md` for the full walkthrough.

## Quick Start (Development, no Docker)

```bash
# Backend (uses backend/.env)
cd backend && uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Seed the same demo data (run from the repository root)
make seed

# Frontend
cd frontend && npm run dev
```

Start the alert worker with `make worker` (or set `WORKER_EMBEDDED=true` in
`backend/.env`). The frontend proxies `/api` to the backend automatically.

## Environment Variables

| Variable | Description |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string |
| `REDIS_URL` | Redis connection for rate limiting |
| `ACCESS_TOKEN_SECRET` | JWT access token secret |
| `REFRESH_TOKEN_SECRET` | JWT refresh token secret |
| `CORS_ORIGINS` | Allowed frontend origins (JSON array) |
| `INGEST_API_KEY` | API key for ingestion |

## Creating Users

Users are created directly in the database. You can use the Python script:

```bash
cd backend && uv run python -c "
import asyncio
from app.core.database import async_session_maker
from app.models.user import User
from app.core.security import hash_password

async def create_user():
    async with async_session_maker() as session:
        from sqlalchemy import select
        user = User(
            username='admin',
            email='admin@demo.local',
            password=hash_password('adminpass123'),
            role='ADMIN',
            tenant=None,  # Global admin
            status='ACTIVE'
        )
        session.add(user)
        await session.commit()
        print('User created: admin@demo.local')

asyncio.run(create_user())
"
```

## API Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/api/auth/login` | User login |
| POST | `/api/auth/logout` | User logout |
| POST | `/api/ingest` | Ingest single event |
| GET | `/api/events` | Search events |
| GET | `/api/dashboard` | Dashboard statistics |
| GET | `/api/stats/summary` | Summary statistics |

## Project Structure

```
├── backend/           # FastAPI API
│   ├── app/           # Application code
│   └── scripts/       # Utility scripts
├── frontend/          # React + Vite
├── ingest/            # Standalone syslog listener
├── docs/              # Documentation
└── samples/           # Sample log files
```

## Security

- JWT access (15 min) + refresh (30 day) tokens
- bcrypt password hashing  
- Login rate limiting
- Tenant isolation (VIEWER users can only see their tenant's data)

## Database Schema

See `docs/schema.md` for the full data model.