#!/bin/bash
# Local development startup script
# Reads APP_PORT from backend/.env and starts uvicorn on that port

set -e

# Load environment variables from backend/.env if it exists
if [ -f "$(dirname "$0")/.env" ]; then
    echo "Loading environment from backend/.env"
    set -a
    source "$(dirname "$0")/.env"
    set +a
fi

# Determine port: APP_PORT from env file -> PORT env var -> default 4501
PORT="${APP_PORT:-${PORT:-4501}}"

# Extract DATABASE_URL for display
if [ -n "$DATABASE_URL" ]; then
    echo "Database: ${DATABASE_URL%%/*}"
fi

echo "Starting backend on port $PORT..."
export APP_PORT="$PORT"
uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --reload
