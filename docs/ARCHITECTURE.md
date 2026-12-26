# QueueFlow Architecture

QueueFlow is a multi-tenant Appointment Booking and Smart Queue Management SaaS platform built with a **FastAPI** backend, **Next.js 15** frontend, **PostgreSQL** as the authoritative data store, **Redis** for caching/pub-sub/brokerage, **Celery** for asynchronous jobs, and **Nginx** as the reverse proxy entrypoint.

---

## 1. System Architecture Diagram

```mermaid
flowchart TB
    subgraph Clients["Clients"]
        Web["Staff & Admin Dashboard\n(Next.js 15 / React 19)"]
        Booking["Public Booking Pages\n(/api/v1/public/*)"]
        TV["Waiting-Room Displays\n(Zero-PII Display Token)"]
    end

    subgraph Edge["Edge / Reverse Proxy"]
        Nginx["Nginx 1.27\nRate Limits, Security Headers,\nHTTP + WS Upgrade"]
    end

    subgraph App["Application Tier (internal Docker network)"]
        Frontend["Next.js Standalone Server\n(:3000)"]
        API["FastAPI / Uvicorn\n(:8000, 2 workers)"]
        WS["WebSocket ConnectionManager\n+ redis_pubsub_listener()"]
        Worker["Celery Worker\n(--concurrency=4)"]
        Beat["Celery Beat\n(30s & 300s schedules)"]
    end

    subgraph Data["Data & Messaging Tier (internal only)"]
        PG[("PostgreSQL 16\nAuthoritative Source of Truth\nRLS + btree_gist + Atomic Counters")]
        Redis[("Redis 7\nDB 0: Cache & Pub/Sub\nDB 1: Celery Broker\nDB 2: Celery Results")]
    end

    subgraph External["Optional / Abstracted Providers"]
        Notif["SMTP / Generic HTTP SMS /\nTelegram Bot API / Dev JSONL Outbox"]
        Pay["PaymentProvider Interface\n(Default: UnconfiguredPaymentProvider)"]
    end

    Web --> Nginx
    Booking --> Nginx
    TV --> Nginx

    Nginx -->|"/"| Frontend
    Nginx -->|"/api/*"| API
    Nginx -->|"/api/v1/ws/*"| WS

    API --> WS
    API --> PG
    API -->|"cache_* / publish_event()"| Redis
    Redis -->|"psubscribe org:*, display:*"| WS

    Beat -->|"DB 1"| Redis
    Redis -->|"DB 1"| Worker
    Worker -->|"DB 2"| Redis
    Worker --> PG
    Worker --> Notif
    API -.->|"Billing checkout stub"| Pay
```

---

## 2. Technology Stack

| Layer | Implementation | Reference |
| --- | --- | --- |
| Backend API | FastAPI `>=0.115.0`, Uvicorn `[standard] >=0.30.0`, Python `>=3.12` | [pyproject.toml](file:///home/gebre/projects/queueflow/backend/pyproject.toml) |
| ORM & Migrations | SQLAlchemy `>=2.0.35`, Alembic `>=1.13.0`, Psycopg 3 (`psycopg[binary]`) | [database.py](file:///home/gebre/projects/queueflow/backend/app/core/database.py) |
| Validation & Config | Pydantic `>=2.9.0`, `pydantic-settings >=2.5.0`, `email-validator` | [config.py](file:///home/gebre/projects/queueflow/backend/app/core/config.py) |
| Auth & Crypto | `argon2-cffi >=23.1.0`, `PyJWT >=2.9.0`, `cryptography >=43.0.0` (Fernet) | [crypto.py](file:///home/gebre/projects/queueflow/backend/app/security/crypto.py) |
| Rate Limiting | `slowapi >=0.1.9` (app layer) + Nginx `limit_req_zone` (edge layer) | [rate_limit.py](file:///home/gebre/projects/queueflow/backend/app/core/rate_limit.py) |
| Real-Time & Async | Redis `>=5.1.0`, Celery `>=5.4.0`, `websockets >=13.0` | [celery_app.py](file:///home/gebre/projects/queueflow/backend/app/workers/celery_app.py) |
| Frontend | Next.js `^15.1.0` (standalone), React `^19.0.0`, TanStack Query `^5.62.0`, Tailwind CSS `^3.4.17`, Recharts `^2.15.0`, Zod, React Hook Form | [package.json](file:///home/gebre/projects/queueflow/frontend/package.json) |
| Reverse Proxy | Nginx `1.27-alpine` | [nginx.conf](file:///home/gebre/projects/queueflow/infrastructure/nginx/nginx.conf) |
| Production DB / Cache | PostgreSQL `16-alpine`, Redis `7-alpine` | [docker-compose.yml](file:///home/gebre/projects/queueflow/docker-compose.yml) |

> **Note on local dev scripts:** [dev-local-services.sh](file:///home/gebre/projects/queueflow/scripts/dev-local-services.sh) provisions isolated local PostgreSQL 18 (`127.0.0.1:54329`) and Redis 8 (`127.0.0.1:63799`) instances in `/tmp` for rootless development and testing without Docker.

---

## 3. Backend Module Boundaries

The backend lives under `backend/app/` with clear separation between HTTP transport, security/authz, domain services, persistence, async workers, and real-time delivery:

```text
backend/app/
├── main.py                  # FastAPI factory, lifespan, CORS, security headers, exception handlers, router mounting
├── core/
│   ├── config.py            # Pydantic Settings, env parsing, production secret validation
│   ├── database.py          # SQLAlchemy engine, SessionLocal, RLS set_config helpers, get_db / session_scope
│   ├── exceptions.py        # AppError hierarchy (400, 401, 403, 404, 409, 422, PlanLimitError)
│   ├── logging.py           # Structured JSON logger with secret/PII regex and key redaction
│   ├── rate_limit.py        # SlowAPI Limiter keyed by remote address (disabled in testing)
│   ├── seed.py              # Development-only demo seed (refuses to run in production)
│   └── utils.py             # slugify, ZoneInfo resolution, UTC coercion, reference codes, phone normalization
├── models/
│   ├── base.py              # UUIDMixin, TimestampMixin, StrEnums, state transition tables
│   ├── auth.py              # Users, roles, permissions, organizations, memberships, settings, tokens
│   ├── operations.py        # Branches, services, categories, staff, assignments, schedules, counters, customers
│   ├── scheduling.py        # Appointments, history, queues, daily counters, tickets, events, display tokens
│   └── platform.py          # Notification templates/logs, Telegram links, subscriptions, usage, invoices, audit logs
├── schemas/
│   └── common.py            # APIModel, ErrorResponse, MessageResponse, PaginatedResponse
├── security/
│   ├── crypto.py            # Argon2id hashing, SHA-256 token hashing, JWT access/refresh, Fernet secret encryption
│   └── rbac.py              # RoleName enum, Permission enum, ROLE_PERMISSIONS matrix, has_permission()
├── api/
│   ├── deps.py              # Cookie/Bearer extraction, CSRF verification, AuthContext, RLS binding, RBAC deps
│   └── v1/
│       ├── health.py        # /health, /ready
│       ├── auth.py          # /auth/*
│       ├── organizations.py # /organizations/*
│       ├── business.py      # /branches, /services, /staff, /schedule-exceptions, /counters, /customers
│       ├── appointments.py  # /availability, /appointments/*
│       ├── queues.py        # /queues/*, /queue-tickets/*, /display-tokens/*
│       ├── public.py        # /public/* (zero-auth booking, ticket status, waiting-room displays)
│       ├── platform.py      # /dashboard/*, /notifications, /notification-templates, /billing/*, /audit-logs, /admin/*
│       └── ws.py            # /ws/branch/{branch_id}, /ws/display/{display_token}
├── services/
│   ├── scheduling.py        # Slot computation, booking with row locks, status transitions, rescheduling
│   ├── queue_engine.py      # Atomic daily counters, FIFO / APPOINTMENT_PRIORITY / WEIGHTED_PRIORITY, wait estimates, display snapshots
│   ├── analytics.py         # Dashboard overview and historical analytics histograms/rates
│   ├── billing.py           # PLAN_CATALOG, plan limit enforcement, PaymentProvider ABC
│   ├── audit.py             # Redacted AuditLog persistence
│   └── redis_client.py      # Sync/async Redis clients, graceful degradation helpers, pub/sub publisher
├── notifications/
│   └── service.py           # Bilingual (en/am) default templates, idempotent enqueue, SMTP/HTTP SMS/Telegram/Dev adapters
├── websocket/
│   └── manager.py           # In-memory channel ConnectionManager + Redis psubscribe bridge task
└── workers/
    └── celery_app.py        # Celery app, beat schedule, notification dispatch & appointment reminder tasks
```

Note that `backend/app/repositories/` exists as an empty directory; data access currently lives directly inside `services/` and `api/v1/` routers using SQLAlchemy 2.0 `select()` statements.

---

## 4. Authoritative PostgreSQL + Redis + Celery + WebSocket Flow

QueueFlow treats **PostgreSQL as the single source of truth**. Redis accelerates delivery and broadcasts state changes, while Celery performs asynchronous side effects. If Redis is unavailable, `redis_client.py` logs a warning and returns `None`/`False` so database-backed reads and writes continue without failing.

### 4.1 Booking & Queue Write Flow

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI Route
    participant PG as PostgreSQL
    participant Redis as Redis Pub/Sub (DB 0)
    participant WS as WebSocket Manager
    participant Beat as Celery Beat / Worker

    Client->>API: POST /api/v1/queues/{id}/call-next
    API->>PG: SELECT ... FROM queues WHERE id=? FOR UPDATE
    API->>PG: Ordered WAITING tickets (policy engine)
    API->>PG: SELECT ... FROM queue_tickets WHERE id=? FOR UPDATE
    API->>PG: UPDATE ticket status=CALLED, increment priority_served_streak
    API->>PG: Increment queues.event_seq & INSERT queue_events (no PII)
    API->>Redis: PUBLISH org:{org_id}:branch:{branch_id} (event JSON)
    API->>Redis: PUBLISH display:branch:{branch_id} (zero-PII event JSON)
    API->>PG: COMMIT
    API-->>Client: 200 OK (ticket JSON)

    Redis-->>WS: pmessage (org:* / display:*)
    WS-->>Client: Broadcast JSON to connected sockets

    Note over Beat,PG: Separate async notification cycle
    Beat->>PG: Poll PENDING/FAILED notifications (every 30s)
    Beat->>PG: Deliver via adapter, update status & attempts
```

### 4.2 Redis Logical Databases

| Redis DB | Env Var | Purpose |
| --- | --- | --- |
| `0` | `REDIS_URL` | Optional cache helpers (`cache_get`/`cache_set`/`cache_delete`) and Pub/Sub (`org:*`, `display:*`) |
| `1` | `CELERY_BROKER_URL` | Celery task queue broker |
| `2` | `CELERY_RESULT_BACKEND` | Celery task result storage |

### 4.3 Multi-Worker WebSocket Fan-Out

On FastAPI startup (when `APP_ENV != "testing"`), the lifespan hook in [main.py](file:///home/gebre/projects/queueflow/backend/app/main.py) launches `redis_pubsub_listener()` as a background `asyncio` task. It subscribes via `PSUBSCRIBE org:* display:*` and relays every `pmessage` to the local process's `ws_manager.broadcast_local(channel, data)`. Because every Uvicorn worker runs this listener, a mutation handled on Worker A immediately reaches WebSocket clients connected to Worker B. If Redis drops, the listener retries every 3 seconds.

### 4.4 Real-Time Event Ordering & Zero-PII Channels

Each `Queue` maintains a monotonically increasing integer `event_seq` updated under `SELECT ... FOR UPDATE`. Every mutation writes an immutable row to `queue_events` and publishes to two channels:

1. **Private staff channel:** `org:{organization_id}:branch:{branch_id}` — authenticated via JWT access token or `qf_access_token` cookie and verified membership.
2. **Public display channel:** `display:branch:{branch_id}` — accessed via an opaque, revocable `DisplayToken`.

Queue events explicitly omit customer names, phone numbers, emails, and notes; they carry only IDs, `ticket_number`, `status`, `priority_class`, `sequence_number`, and operational metadata such as `counter_label` or `estimated_wait_minutes`.

### 4.5 Celery Background Schedules

Configured in [celery_app.py](file:///home/gebre/projects/queueflow/backend/app/workers/celery_app.py) with `task_acks_late=True`, `worker_prefetch_multiplier=1`, and UTC timezone:

- `dispatch-pending-notifications` (every `30s`): processes up to 50 `PENDING` or retryable `FAILED` notifications where `attempts < max_attempts`.
- `send-appointment-reminders` (every `300s`): finds `CONFIRMED` appointments with `reminder_sent = False` starting within the next 24 hours, enqueues idempotent reminder notifications, and sets `reminder_sent = True`.
- `deliver_notification_task(notification_id)`: on-demand single-message task with `max_retries=3` and exponential backoff (`30 * 2^(attempts-1)` seconds).

---

## 5. Multi-Tenant Isolation Model

QueueFlow enforces defense-in-depth multi-tenancy across three layers:

1. **Application authorization (`get_auth_context`):** Every tenant request resolves an active `OrganizationMember` for the user (from `X-Organization-Id` header or the user's earliest active membership). Cross-tenant access attempts return `403 TENANT_ACCESS_DENIED`. Platform admins (`is_platform_admin=True`) can inspect/operate across orgs explicitly.
2. **Explicit tenant scoping in queries:** All service and router queries filter by `organization_id == ctx.org_id`.
3. **PostgreSQL Row-Level Security (RLS):** `get_auth_context` invokes `set_tenant_context(db, org.id)`, which runs:
   ```sql
   SELECT set_config('app.current_org_id', :org_id, true)
   ```
   The `is_local => true` flag scopes the setting strictly to the current database transaction, preventing tenant context leakage across pooled SQLAlchemy connections. On transaction end, an event listener clears `session.info["organization_id"]`. The RLS policy on all 21 tenant-scoped operational tables denies access for any `NOBYPASSRLS` role when `app.current_org_id` is unset or mismatched.

Public endpoints (`/api/v1/public/*`) resolve the target organization by business `slug` or opaque token (`Appointment.public_token`, `QueueTicket.public_token`, `DisplayToken.token`) and return strictly scoped, minimal projections.

---

## 6. Localization & Regional Defaults

QueueFlow is designed for Ethiopian businesses as well as international deployments without hardcoding external local providers:

| Dimension | Default | Support in Code |
| --- | --- | --- |
| Languages | `en` (English) | `en` and `am` (Amharic) validated via `pattern="^(en|am)$"` on users, bookings, customers, and notification templates; bilingual `DEFAULT_TEMPLATES` in [service.py](file:///home/gebre/projects/queueflow/backend/app/notifications/service.py); `Service.name_am` for Amharic service names. |
| Currency | `ETB` (Ethiopian Birr) | Per-organization `default_currency`, per-service `currency`, per-subscription/invoice `currency`. `PLAN_CATALOG` defines suggested pricing in both `ETB` and `USD`. |
| Timezone | `Africa/Addis_Ababa` | Per-organization `default_timezone` and per-branch `timezone`. All timestamps are stored as timezone-aware UTC (`DateTime(timezone=True)`). Local day boundaries, slot generation, daily queue counters (`_branch_today`), and analytics peak-hour histograms convert using Python `ZoneInfo` (falling back to `UTC` if invalid). |
