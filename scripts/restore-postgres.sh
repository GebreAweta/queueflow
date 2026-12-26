#!/usr/bin/env bash
set -euo pipefail

# QueueFlow PostgreSQL restore script.
if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <backup.dump>"
  exit 1
fi
DUMP_FILE="$1"
DB_URL="${DATABASE_URL:-postgresql://queueflow@127.0.0.1:54329/queueflow}"
DB_URL="${DB_URL/postgresql+psycopg:/postgresql:}"

if [ -f "${DUMP_FILE}.sha256" ]; then
  sha256sum -c "${DUMP_FILE}.sha256"
fi
pg_restore --clean --if-exists --no-owner --no-privileges --dbname="$DB_URL" "$DUMP_FILE"
echo "Restore completed from ${DUMP_FILE}"
