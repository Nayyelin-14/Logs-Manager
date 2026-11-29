# Localhost Development Setup

This guide sets up an isolated development environment for Logs-Manager using
separate Neon (PostgreSQL) and Redis resources — never production credentials.

## Prerequisites

1. Isolated Neon PostgreSQL project (dev, not production)
2. Isolated Redis (Upstash namespace or local Docker Redis)
3. Python 3.13+ with venv
4. Node.js 22+ (for frontend)

## Step 1: Configure isolated Neon database

Create a new Neon project for development. Run the migration:

```bash
cd backend
python -m alembic upgrade head
```

## Step 2: Configure isolated Redis

Option A — Local Redis (recommended for dev):
```bash
docker run -d --name logs-redis-dev -p 6379:6379 redis:alpine
REDIS_URL=redis://localhost:6379
```

Option B — Upstash dev namespace:
Create a separate database in your Upstash console. Do NOT use the production database URL.

## Step 3: Configure backend/.env

```bash
cp backend/.env.localhost.example backend/.env
# Edit backend/.env with your isolated Neon + Redis credentials
# Generate new ACCESS_TOKEN_SECRET, REFRESH_TOKEN_SECRET, INGEST_API_KEY
```

## Step 4: Seed demo data

```bash
cd backend
SEED_ADMIN_PASSWORD=AdminPass123! \
SEED_VIEWER_A_PASSWORD=ViewerAPass123! \
SEED_VIEWER_B_PASSWORD=ViewerBPass123! \
python scripts/seed_demo_data.py
```

## Step 5: Run tests

```bash
cd backend
make test
```

## Step 6: Run acceptance checks

```bash
make verify
```

## Security Notes

- Never copy production DATABASE_URL, REDIS_URL, ACCESS_TOKEN_SECRET, or
  REFRESH_TOKEN_SECRET to localhost.
- Generate new secrets for development.
- Gmail refresh tokens from production should not be reused for dev —
  re-authorize separately if needed.
