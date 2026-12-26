# QueueFlow Deployment & Operations Guide

This guide covers Linux host setup (Kali / Ubuntu / Debian), secret generation, development vs. production Docker Compose stacks, Nginx reverse proxy & TLS configuration, Alembic migrations, PostgreSQL backup/restore, Redis/Celery operations, monitoring, and known external provider limitations.

---

## 1. Host Prerequisites (Kali / Ubuntu / Debian)

### Option A: Containerized Deployment (Recommended)

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg git openssl

# Install Docker Engine + Compose plugin (Ubuntu/Debian/Kali)
# On Debian/Ubuntu use Docker's official APT repo; on Kali, docker.io + docker-compose-v2:
sudo apt-get install -y docker.io docker-compose-plugin || sudo apt-get install -y docker.io docker-compose-v2
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"
```

Verify:

```bash
docker --version
docker compose version
```

### Option B: Rootless Local Services (Dev / Testing Without Docker)

The repository includes [dev-local-services.sh](file:///home/gebre/projects/queueflow/scripts/dev-local-services.sh), which starts isolated PostgreSQL 18 (`127.0.0.1:54329`) and Redis 8 (`127.0.0.1:63799`) instances in `/tmp`, creates `queueflow` and `queueflow_test` databases, and provisions a `NOBYPASSRLS` role named `queueflow_app`:

```bash
./scripts/dev-local-services.sh start
./scripts/dev-local-services.sh status
./scripts/dev-local-services.sh stop
```

---

## 2. Environment Setup & Secret Generation

Copy the example environment file:

```bash
cp .env.example .env
```

Generate cryptographically strong secrets and replace all `CHANGE_ME_*` placeholders in `.env`:

```bash
# SECRET_KEY (>=32 chars; validated at startup in production)
python3 -c "import secrets; print(secrets.token_urlsafe(48))"

# ENCRYPTION_KEY (Fernet key for encrypting provider credentials at rest)
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# POSTGRES_PASSWORD
openssl rand -base64 32 | tr -d '/+='
```

Key environment variables ([.env.example](file:///home/gebre/projects/queueflow/.env.example)):

| Variable | Production Requirement |
| --- | --- |
| `APP_ENV` | `production` (enables secret validation, disables `/docs` & `/redoc`, blocks demo seed) |
| `SECRET_KEY` | Strong random string, `>= 32` chars, must not contain `dev-only` or `CHANGE_ME` |
| `ENCRYPTION_KEY` | Dedicated Fernet key (recommended; otherwise derived from `SECRET_KEY`) |
| `COOKIE_SECURE` | Must be `true` in production (enforced by `validate_production_secrets()`) |
| `COOKIE_SAMESITE` | `lax` (default) or `strict` |
| `CORS_ORIGINS` | Comma-separated exact HTTPS origins (e.g., `https://app.example.com`) |
| `POSTGRES_PASSWORD` | Required by `docker-compose.yml` (`:?` fails fast if unset) |
| `NEXT_PUBLIC_API_URL` | `/api/v1` (relative path via Nginx in production) |
| `NEXT_PUBLIC_WS_URL` | `/api/v1/ws` (or `wss://app.example.com/api/v1/ws`) |
| `DEFAULT_TIMEZONE` | `Africa/Addis_Ababa` (or deployment timezone) |
| `DEFAULT_CURRENCY` | `ETB` (or target currency code) |
| `DEFAULT_LANGUAGE` | `en` (supports `en`, `am`) |

---

## 3. Docker Compose: Production vs. Development

### 3.1 Production (`docker-compose.yml`)

Services run as non-root users (`appuser` in [backend.Dockerfile](file:///home/gebre/projects/queueflow/infrastructure/docker/backend.Dockerfile), `nextjs` in [frontend.Dockerfile](file:///home/gebre/projects/queueflow/infrastructure/docker/frontend.Dockerfile)) on an isolated `internal` bridge network. **PostgreSQL and Redis expose no host ports.** Only Nginx binds `80:80` and `443:443`.

| Service | Command / Image | Resource Limits |
| --- | --- | --- |
| `postgres` | `postgres:16-alpine` + `postgres-init.sql` (`pgcrypto`, `btree_gist`) | `2G` RAM, `2.0` CPUs |
| `redis` | `redis:7-alpine` (`--appendonly yes --maxmemory 512mb --maxmemory-policy allkeys-lru`) | `768M` RAM, `1.0` CPU |
| `backend` | `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2` | `1G` RAM, `2.0` CPUs |
| `celery-worker` | `celery -A app.workers.celery_app:celery_app worker --loglevel=INFO --concurrency=4` | `1G` RAM, `1.0` CPU |
| `celery-beat` | `celery -A app.workers.celery_app:celery_app beat --loglevel=INFO --schedule=/tmp/celerybeat-schedule` | `256M` RAM, `0.5` CPU |
| `frontend` | `node server.js` (Next.js standalone output) | `1G` RAM, `1.0` CPU |
| `nginx` | `nginx:1.27-alpine` (single public entrypoint) | Default |

Start production stack:

```bash
docker compose up --build -d
docker compose ps
```

### 3.2 Development (`docker-compose.yml` + `docker-compose.dev.yml`)

[docker-compose.dev.yml](file:///home/gebre/projects/queueflow/docker-compose.dev.yml) overrides bind ports strictly to `127.0.0.1` (never `0.0.0.0`), sets `APP_ENV=development`, `DEBUG=true`, `COOKIE_SECURE=false`, enables `--reload` for Uvicorn, and mounts source volumes:

- PostgreSQL: `127.0.0.1:5432`
- Redis: `127.0.0.1:6379`
- Backend API: `127.0.0.1:8000`
- Frontend: `127.0.0.1:3000`
- Nginx: `127.0.0.1:8080`

```bash
make docker-up
# or: docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d
make docker-down
```

---

## 4. Nginx Reverse Proxy & TLS

[nginx.conf](file:///home/gebre/projects/queueflow/infrastructure/nginx/nginx.conf) configures:
- Upstream keepalive pools (`backend:8000`, `frontend:3000`)
- `limit_req_zone` rate limits (`auth_limit`: `5r/s`, `burst=10`; `api_limit`: `30r/s`, `burst=60`)
- Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`, `server_tokens off`)
- WebSocket upgrade proxy on `/api/v1/ws` with `3600s` read/send timeouts
- Health endpoint `GET /nginx-health`

> **TLS action required:** `docker-compose.yml` publishes port `443:443` and mounts `./infrastructure/nginx/certs:/etc/nginx/certs:ro`, **but the default `nginx.conf` currently only contains a `listen 80;` server block.** Because `COOKIE_SECURE=true` is mandatory in production, browsers will drop auth cookies over plain HTTP. Before going live, place TLS certificates (`fullchain.pem`, `privkey.pem`) in `infrastructure/nginx/certs/` and configure HTTPS termination:

```nginx
server {
    listen 80;
    server_name app.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name app.example.com;

    ssl_certificate     /etc/nginx/certs/fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    ssl_prefer_server_ciphers on;

    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    # Include the same proxy locations and security headers from nginx.conf
}
```

Note also that if terminating TLS at an external load balancer or Cloudflare, adjust `X-Forwarded-Proto` handling accordingly and keep `COOKIE_SECURE=true`.

---

## 5. Alembic Migrations & Demo Seeding

Run database migrations after PostgreSQL is healthy:

```bash
# Containerized
docker compose exec backend alembic upgrade head

# Local venv
make migrate
```

Verify current revision:

```bash
docker compose exec backend alembic current
```

### Dedicated Non-Superuser Role for RLS (Recommended Production Hardening)

By default, `POSTGRES_USER` owns the database and has `SUPERUSER` privileges (bypassing PostgreSQL RLS). To enforce RLS at the database engine layer, run migrations with the owner account, then configure `backend`, `celery-worker`, and `celery-beat` to connect as a `NOBYPASSRLS` application role with `SELECT, INSERT, UPDATE, DELETE` grants on application tables.

### Demo Seed (Development Only)

```bash
SEED_DEMO_PASSWORD='YourDevPassword123!' make seed
```

`app.core.seed` refuses to execute when `APP_ENV=production`.

---

## 6. PostgreSQL Backup & Restore Runbook

### 6.1 Logical Backup (`pg_dump`)

```bash
BACKUP_FILE="queueflow_$(date -u +%Y%m%dT%H%M%SZ).dump"
docker compose exec -T postgres pg_dump \
  -U "${POSTGRES_USER:-queueflow}" \
  -d "${POSTGRES_DB:-queueflow}" \
  -Fc --no-owner --no-acl > "/backups/${BACKUP_FILE}"

# Verify archive integrity
pg_restore --list "/backups/${BACKUP_FILE}" | head -n 20
```

Encrypt and copy backups off-host (e.g., object storage or encrypted remote volume) on a cron schedule, retaining daily snapshots according to your `BusinessSettings.retention_days` policy (default `365` days).

### 6.2 Restore (`pg_restore`)

```bash
# Stop writers first to maintain consistency
docker compose stop backend celery-worker celery-beat

# Restore into a fresh database (recommended) or clean target
docker compose exec -T postgres psql -U "${POSTGRES_USER:-queueflow}" -d postgres \
  -c "DROP DATABASE IF EXISTS ${POSTGRES_DB:-queueflow};"
docker compose exec -T postgres psql -U "${POSTGRES_USER:-queueflow}" -d postgres \
  -c "CREATE DATABASE ${POSTGRES_DB:-queueflow};"
docker compose exec -T postgres psql -U "${POSTGRES_USER:-queueflow}" -d "${POSTGRES_DB:-queueflow}" \
  -f /docker-entrypoint-initdb.d/01-init.sql

docker compose exec -T postgres pg_restore \
  -U "${POSTGRES_USER:-queueflow}" \
  -d "${POSTGRES_DB:-queueflow}" \
  --clean --if-exists --no-owner --no-acl < "/backups/${BACKUP_FILE}"

# Re-check Alembic version and start services
docker compose start backend celery-worker celery-beat
docker compose exec backend alembic current
```

---

## 7. Redis & Celery Operations

- **Redis persistence:** Production runs `--appendonly yes` with volume `redis_data` and `--maxmemory 512mb --maxmemory-policy allkeys-lru`. Note that Redis holds ephemeral cache/pub-sub state (DB 0) and Celery queues/results (DB 1/2), while PostgreSQL remains authoritative.
- **Inspect Celery workers & scheduled tasks:**
  ```bash
  docker compose exec celery-worker celery -A app.workers.celery_app:celery_app inspect ping
  docker compose exec celery-worker celery -A app.workers.celery_app:celery_app inspect active
  docker compose exec celery-worker celery -A app.workers.celery_app:celery_app inspect stats
  ```
- **Manual beat/worker commands (local venv):** `make worker` and `make beat`.
- **Single Beat instance:** Run only **one** `celery-beat` replica to avoid duplicate scheduling (notifications are still deduplicated via `Notification.idempotency_key` and `Appointment.reminder_sent`).

---

## 8. Monitoring & Health Checks

| Endpoint / Check | Purpose | Healthy Response |
| --- | --- | --- |
| `GET /nginx-health` | Nginx liveness | `200 ok` |
| `GET /api/v1/health` | Backend process liveness | `200 {"status": "ok", "service": "queueflow-backend"}` |
| `GET /api/v1/ready` | PostgreSQL `SELECT 1` + Redis ping | `200` (`503` if PostgreSQL unreachable; `200` with `redis: "degraded"` if only Redis is down) |
| `GET /api/v1/admin/system-health` | Platform admin summary (DB, Redis, org/user totals) | `200` |
| Celery healthcheck | `celery inspect ping` inside `celery-worker` container | `pong` |

All backend logs are structured JSON written to `stdout` with automatic secret/PII redaction ([logging.py](file:///home/gebre/projects/queueflow/backend/app/core/logging.py)). Collect them with Docker log drivers, Loki, Vector, or your preferred aggregator.

---

## 9. Known External Provider Limitations

QueueFlow ships with **provider-agnostic abstractions** and does **not** bundle or assume third-party commercial SaaS credentials:

| Capability | Default Mode | What Exists in Code | Limitation / Action to Go Live |
| --- | --- | --- | --- |
| **Email** | `EMAIL_PROVIDER=dev` | `DevLocalAdapter` writes JSONL to `notifications_dev_outbox/email.jsonl`; `SMTPEmailAdapter` uses `smtplib` with optional STARTTLS | Must set `EMAIL_PROVIDER=smtp` and valid `SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD`/`SMTP_FROM`. Note: `/auth/forgot-password` does not yet enqueue an email. |
| **SMS** | `SMS_PROVIDER=dev` | `DevLocalAdapter` writes JSONL to `notifications_dev_outbox/sms.jsonl`; `GenericHTTPsmsAdapter` POSTs `{to, from, message, idempotency_key}` with Bearer auth | No specific Ethiopian or global SMS vendor SDK is bundled. Set `SMS_PROVIDER=http`, `SMS_API_URL`, `SMS_API_KEY`, and `SMS_SENDER_ID` matching a gateway or adapter webhook you operate. |
| **Telegram** | `TELEGRAM_PROVIDER=dev` | `DevLocalAdapter` writes JSONL to `notifications_dev_outbox/telegram.jsonl`; `TelegramBotAdapter` calls `https://api.telegram.org/bot<TOKEN>/sendMessage` | Requires a real bot token (`TELEGRAM_PROVIDER=bot_api`, `TELEGRAM_BOT_TOKEN`). Bot webhook onboarding endpoints are not included. |
| **Payments / Billing** | `PAYMENT_PROVIDER=none` | `PaymentProvider` ABC and `UnconfiguredPaymentProvider` only | No payment gateway (e.g., Stripe, Telebirr, Chapa) is implemented. `POST /api/v1/billing/upgrade-request` creates a `PENDING` invoice and returns `configured: false`, `status: "REQUIRES_PROVIDER_CONFIGURATION"`. Subscriptions must be updated by a configured gateway integration or platform administrator. |
