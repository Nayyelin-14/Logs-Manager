#!/bin/bash
# Localhost verification script for Logs-Manager
# Uses isolated Neon (PostgreSQL) and Redis development resources
# Run this AFTER configuring isolated Neon + Redis and updating backend/.env

set -euo pipefail

BACKEND_DIR="$(cd "$(dirname "$0")/.." && pwd)/backend"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "=== Logs-Manager Localhost Verification ==="
echo ""

# 1. Check environment
if [ ! -f "$BACKEND_DIR/.env" ]; then
    echo "ERROR: backend/.env not found. Copy .env.example and configure isolated Neon + Redis."
    exit 1
fi

echo "1. Backend .env found"

# 2. Check Python venv
if [ ! -f "$BACKEND_DIR/.venv/bin/python" ]; then
    echo "ERROR: Python venv not found at $BACKEND_DIR/.venv"
    exit 1
fi
echo "2. Python venv found"

# 3. Run database migrations
echo "3. Running database migrations..."
cd "$BACKEND_DIR"
set -a && . ./.env && set +a
.venv/bin/python -m alembic upgrade head
echo "   Migrations applied"

# 4. Seed demo data
echo "4. Seeding demo data..."
SEED_DEMO_EVENTS=true .venv/bin/python scripts/seed_demo_data.py
echo "   Demo data seeded"

# 5. Run backend tests
echo "5. Running backend tests..."
TEST_DATABASE_URL="${DATABASE_URL}" .venv/bin/python -m pytest -q
echo "   Backend tests passed"

# 6. Run acceptance check
echo "6. Running acceptance checks..."
cd "$REPO_ROOT"
set -a && . .env && set +a
bash scripts/acceptance_check.sh
echo "   Acceptance checks passed"

echo ""
echo "=== Localhost verification complete ==="
