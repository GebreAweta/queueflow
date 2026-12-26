#!/usr/bin/env bash
set -euo pipefail

# Starts isolated local PostgreSQL 18 and Redis 8 instances in /tmp for dev/testing
# without requiring root or Docker daemon.

PG_DIR="/tmp/queueflow-pg"
PG_PORT="${PG_PORT:-54329}"
PG_BIN="/usr/lib/postgresql/18/bin"
REDIS_DIR="/tmp/queueflow-redis"
REDIS_PORT="${REDIS_PORT:-63799}"

ACTION="${1:-start}"

start_services() {
  mkdir -p "$PG_DIR" "$REDIS_DIR"

  if [ ! -f "$PG_DIR/PG_VERSION" ]; then
    echo "Initializing PostgreSQL cluster in $PG_DIR..."
    "$PG_BIN/initdb" -D "$PG_DIR" -U queueflow --auth=trust --encoding=UTF8 >/dev/null
    cat >> "$PG_DIR/postgresql.conf" <<EOF
listen_addresses = '127.0.0.1'
port = $PG_PORT
unix_socket_directories = '$PG_DIR'
max_connections = 100
shared_buffers = 128MB
EOF
  fi

  if ! "$PG_BIN/pg_isready" -h 127.0.0.1 -p "$PG_PORT" >/dev/null 2>&1; then
    echo "Starting PostgreSQL on 127.0.0.1:$PG_PORT..."
    "$PG_BIN/pg_ctl" -D "$PG_DIR" -l "$PG_DIR/postgres.log" start >/dev/null
  fi

  # Ensure databases exist
  "$PG_BIN/psql" -h 127.0.0.1 -p "$PG_PORT" -U queueflow -d postgres -tc "SELECT 1 FROM pg_database WHERE datname='queueflow'" | grep -q 1 \
    || "$PG_BIN/createdb" -h 127.0.0.1 -p "$PG_PORT" -U queueflow queueflow
  "$PG_BIN/psql" -h 127.0.0.1 -p "$PG_PORT" -U queueflow -d postgres -tc "SELECT 1 FROM pg_database WHERE datname='queueflow_test'" | grep -q 1 \
    || "$PG_BIN/createdb" -h 127.0.0.1 -p "$PG_PORT" -U queueflow queueflow_test

  # Ensure non-superuser app role exists so RLS policies are enforced even during tests
  "$PG_BIN/psql" -h 127.0.0.1 -p "$PG_PORT" -U queueflow -d postgres -c \
    "DO \$\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'queueflow_app') THEN CREATE ROLE queueflow_app LOGIN PASSWORD 'queueflow_app' NOBYPASSRLS; END IF; END \$\$;" >/dev/null

  if ! redis-cli -h 127.0.0.1 -p "$REDIS_PORT" ping >/dev/null 2>&1; then
    echo "Starting Redis on 127.0.0.1:$REDIS_PORT..."
    redis-server --port "$REDIS_PORT" --bind 127.0.0.1 --dir "$REDIS_DIR" --daemonize yes --logfile "$REDIS_DIR/redis.log" --appendonly no --save ""
  fi

  echo "PostgreSQL ready: postgresql+psycopg://queueflow@127.0.0.1:$PG_PORT/queueflow"
  echo "Test DB ready:    postgresql+psycopg://queueflow@127.0.0.1:$PG_PORT/queueflow_test"
  echo "Redis ready:      redis://127.0.0.1:$REDIS_PORT/0"
}

stop_services() {
  if [ -d "$PG_DIR" ] && "$PG_BIN/pg_ctl" -D "$PG_DIR" status >/dev/null 2>&1; then
    "$PG_BIN/pg_ctl" -D "$PG_DIR" stop -m fast >/dev/null
    echo "PostgreSQL stopped."
  fi
  if redis-cli -h 127.0.0.1 -p "$REDIS_PORT" ping >/dev/null 2>&1; then
    redis-cli -h 127.0.0.1 -p "$REDIS_PORT" shutdown nosave >/dev/null 2>&1 || true
    echo "Redis stopped."
  fi
}

case "$ACTION" in
  start) start_services ;;
  stop) stop_services ;;
  status)
    "$PG_BIN/pg_ctl" -D "$PG_DIR" status || true
    redis-cli -h 127.0.0.1 -p "$REDIS_PORT" ping || true
    ;;
  *) echo "Usage: $0 {start|stop|status}"; exit 1 ;;
esac
