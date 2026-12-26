#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

PG_PORT="${PG_PORT:-54329}"
REDIS_PORT="${REDIS_PORT:-63799}"
BACKEND_PORT="${BACKEND_PORT:-8000}"

export DATABASE_URL="postgresql+psycopg://queueflow@127.0.0.1:${PG_PORT}/queueflow"
export REDIS_URL="redis://127.0.0.1:${REDIS_PORT}/0"
export CELERY_BROKER_URL="redis://127.0.0.1:${REDIS_PORT}/1"
export CELERY_RESULT_BACKEND="redis://127.0.0.1:${REDIS_PORT}/2"
export APP_ENV="${APP_ENV:-development}"
export DEBUG="${DEBUG:-true}"
export COOKIE_SECURE="${COOKIE_SECURE:-false}"

"$ROOT_DIR/scripts/dev-local-services.sh" start

cd "$ROOT_DIR/backend"
"$ROOT_DIR/.venv/bin/python" -m alembic upgrade head
"$ROOT_DIR/.venv/bin/python" -m app.core.seed

echo "Starting QueueFlow FastAPI backend on http://127.0.0.1:${BACKEND_PORT} ..."
echo "API Docs: http://127.0.0.1:${BACKEND_PORT}/docs"
exec "$ROOT_DIR/.venv/bin/python" -m uvicorn app.main:app --host 127.0.0.1 --port "$BACKEND_PORT"
