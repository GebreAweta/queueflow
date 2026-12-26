#!/usr/bin/env bash
set -euo pipefail

# QueueFlow PostgreSQL compressed backup script.
BACKUP_DIR="${BACKUP_DIR:-./backups}"
DB_URL="${DATABASE_URL:-postgresql://queueflow@127.0.0.1:54329/queueflow}"
# Convert SQLAlchemy driver prefix if present
DB_URL="${DB_URL/postgresql+psycopg:/postgresql:}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/queueflow-${TIMESTAMP}.dump"

mkdir -p "$BACKUP_DIR"
pg_dump --format=custom --no-owner --no-privileges --file="$OUT_FILE" "$DB_URL"
sha256sum "$OUT_FILE" > "${OUT_FILE}.sha256"
echo "Backup created: ${OUT_FILE}"
