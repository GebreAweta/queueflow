# QueueFlow

**Appointment Booking & Smart Queue Management SaaS**

QueueFlow is a multi-tenant platform that unifies online appointment scheduling, walk-in queue ticketing, live counter calling, waiting-room TV displays, bilingual notifications (English & Amharic), and operational analytics.

- **Backend:** FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL 16 (authoritative source of truth), Redis 7, Celery
- **Frontend:** Next.js 15 (React 19, TypeScript, Tailwind CSS, TanStack Query, Recharts)
- **Edge:** Nginx 1.27 reverse proxy with WebSocket proxying and rate limiting
- **Regional defaults:** `Africa/Addis_Ababa` timezone, `ETB` currency (multi-currency supported), `en`/`am` localization

---

## Documentation

| Document | Contents |
| --- | --- |
| [ARCHITECTURE.md](file:///home/gebre/projects/queueflow/docs/ARCHITECTURE.md) | System diagram, module boundaries, PostgreSQL/Redis/Celery/WebSocket flow, multi-tenant isolation, localization |
| [DATABASE.md](file:///home/gebre/projects/queueflow/docs/DATABASE.md) | All 32 application tables + `alembic_version` (33 total), UUID keys, `btree_gist` exclusion constraint, `uq_queue_daily_counter`, RLS policies, migration strategy |
| [API_SPECIFICATION.md](file:///home/gebre/projects/queueflow/docs/API_SPECIFICATION.md) | Complete `/api/v1/` endpoint reference, WebSockets, dual cookie/Bearer auth + CSRF, error shape |
| [SECURITY.md](file:///home/gebre/projects/queueflow/docs/SECURITY.md) | Threat model, Argon2id, refresh rotation & reuse detection, RLS, RBAC, Fernet encryption, zero-PII displays, clinic data minimization notice |
| [DEPLOYMENT.md](file:///home/gebre/projects/queueflow/docs/DEPLOYMENT.md) | Kali/Ubuntu/Debian setup, Docker Compose prod vs. dev, Nginx & TLS, secrets, backups/restore, Celery ops, provider limitations |
| [DECISIONS.md](file:///home/gebre/projects/queueflow/docs/DECISIONS.md) | Architecture Decision Records (ADRs) for core design choices |

---

## Quick Start (Development with Docker Compose)

```bash
cp .env.example .env
# Edit .env with local development values (see docs/DEPLOYMENT.md for secret generation)

make docker-up
docker compose exec backend alembic upgrade head
```

Localhost-bound development ports (`docker-compose.dev.yml`):

- **Frontend:** `http://127.0.0.1:3000`
- **Backend API:** `http://127.0.0.1:8000` (OpenAPI docs at `/docs`, disabled in production)
- **Nginx proxy:** `http://127.0.0.1:8080`
- **PostgreSQL:** `127.0.0.1:5432`
- **Redis:** `127.0.0.1:6379`

---

## Quick Start (Local Rootless Services)

If you do not want to run Docker locally, use the provided helper script to launch isolated PostgreSQL 18 (`127.0.0.1:54329`) and Redis 8 (`127.0.0.1:63799`) instances in `/tmp`:

```bash
./scripts/dev-local-services.sh start
make migrate
make seed        # Development only — refused when APP_ENV=production
make backend     # FastAPI on http://127.0.0.1:8000
make worker      # Celery worker (separate terminal)
make beat        # Celery beat scheduler (separate terminal)
make frontend    # Next.js on http://127.0.0.1:3000
```

Run the backend test suite:

```bash
make test-backend
```

---

## Key Architectural Highlights

- **Zero double-bookings:** PostgreSQL `excl_appointments_no_staff_overlap` (`btree_gist`) exclusion constraint + row-level staff locks.
- **Atomic queue numbering:** `queue_daily_counters` upsert via `INSERT ... ON CONFLICT DO UPDATE RETURNING` scoped to the branch's local date.
- **Anti-starvation priority queues:** `FIFO`, `APPOINTMENT_PRIORITY`, and `WEIGHTED_PRIORITY` policies backed by persistent `priority_served_streak`.
- **Defense-in-depth multi-tenancy:** RBAC + explicit `organization_id` scoping + fail-closed PostgreSQL Row-Level Security (`set_config('app.current_org_id', ..., true)`) on 21 tenant tables.
- **Zero-PII public surfaces:** Waiting-room displays and expiring ticket-tracking links use opaque tokens and never expose customer names, phones, emails, or notes.
- **Provider-agnostic adapters:** Email (SMTP / dev outbox), SMS (generic HTTP / dev outbox), Telegram (Bot API / dev outbox), and billing (`PaymentProvider` ABC; no external payment gateway configured by default).

---

## Notice

QueueFlow is designed for scheduling and queue management workflows. It is **not** an electronic health record (EHR) system and makes no medical or regulatory compliance certification claims.
