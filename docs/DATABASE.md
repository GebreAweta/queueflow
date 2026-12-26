# QueueFlow Database Design

QueueFlow uses **PostgreSQL 16** (production) with **SQLAlchemy 2.0** and **Alembic**. Every primary key is a UUID (`UUID(as_uuid=True)` with `uuid.uuid4` default), and every table includes timezone-aware `created_at` and `updated_at` columns via `TimestampMixin` ([base.py](file:///home/gebre/projects/queueflow/backend/app/models/base.py)).

> **Table count note:** The application models define **32 tables** across 4 model modules. After running Alembic migrations, PostgreSQL also contains the **`alembic_version`** metadata table, bringing the total table count in a migrated database to **33 tables**.

---

## 1. Required PostgreSQL Extensions

Initialized both by [postgres-init.sql](file:///home/gebre/projects/queueflow/infrastructure/docker/postgres-init.sql) and migration [0001_initial_schema.py](file:///home/gebre/projects/queueflow/backend/migrations/versions/0001_initial_schema.py):

- `pgcrypto`
- `btree_gist` (required for the `excl_appointments_no_staff_overlap` GiST exclusion constraint combining `staff_id =` with `tstzrange &&`)

---

## 2. Entity-Relationship Overview

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ ORGANIZATION_MEMBERS : has
    USERS ||--o{ ORGANIZATION_MEMBERS : joins
    ORGANIZATIONS ||--|| BUSINESS_SETTINGS : configures
    ORGANIZATIONS ||--|| SUBSCRIPTIONS : billed_via
    SUBSCRIPTIONS ||--o{ BILLING_INVOICES : generates
    ORGANIZATIONS ||--o{ USAGE_RECORDS : tracks

    ORGANIZATIONS ||--o{ BRANCHES : owns
    BRANCHES ||--o{ WORKING_HOURS : defines
    BRANCHES ||--o{ SERVICE_COUNTERS : operates
    BRANCHES ||--o{ QUEUES : runs

    ORGANIZATIONS ||--o{ SERVICE_CATEGORIES : groups
    SERVICE_CATEGORIES ||--o{ SERVICES : categorizes
    ORGANIZATIONS ||--o{ STAFF_PROFILES : employs
    SERVICES ||--o{ SERVICE_ASSIGNMENTS : maps
    STAFF_PROFILES ||--o{ SERVICE_ASSIGNMENTS : assigned_to
    STAFF_PROFILES ||--o{ STAFF_SCHEDULES : works
    BRANCHES ||--o{ SCHEDULE_EXCEPTIONS : overrides
    STAFF_PROFILES ||--o{ SCHEDULE_EXCEPTIONS : overrides

    ORGANIZATIONS ||--o{ CUSTOMERS : serves
    CUSTOMERS ||--o{ APPOINTMENTS : books
    APPOINTMENTS ||--o{ APPOINTMENT_HISTORY : records
    APPOINTMENTS ||--o| QUEUE_TICKETS : checks_in_as

    QUEUES ||--o{ QUEUE_DAILY_COUNTERS : numbers
    QUEUES ||--o{ QUEUE_TICKETS : contains
    QUEUES ||--o{ QUEUE_EVENTS : logs
    QUEUES ||--o{ DISPLAY_TOKENS : exposes

    ORGANIZATIONS ||--o{ NOTIFICATION_TEMPLATES : customizes
    ORGANIZATIONS ||--o{ NOTIFICATIONS : dispatches
    CUSTOMERS ||--o{ TELEGRAM_LINKS : links
    ORGANIZATIONS ||--o{ AUDIT_LOGS : audits
```

---

## 3. Complete Table Reference (32 Application Tables + `alembic_version`)

### 3.1 Auth & Tenancy (`app/models/auth.py` — 8 tables)

| # | Table | Purpose | RLS | Key Constraints & Unique Indexes |
| --- | --- | --- | --- | --- |
| 1 | `users` | Platform/tenant user accounts with Argon2id `password_hash`, `is_platform_admin`, `preferred_language` | No | `email` UNIQUE, indexed |
| 2 | `roles` | Role catalog metadata (`name`, `description`, `is_system`) | No | `name` UNIQUE |
| 3 | `permissions` | Permission catalog metadata (`code`, `description`) | No | `code` UNIQUE |
| 4 | `organizations` | Tenant business records (`slug`, `industry`, `default_timezone`, `default_currency`, `default_language`) | No | `slug` UNIQUE, indexed |
| 5 | `organization_members` | User-to-organization membership and assigned `role` | No | `uq_org_member_org_user (organization_id, user_id)` |
| 6 | `business_settings` | Booking notice/horizon, slot interval, walk-in toggle, retention days, `encrypted_provider_credentials` (Fernet) | No | `organization_id` UNIQUE (FK `organizations.id CASCADE`) |
| 7 | `refresh_tokens` | Hashed JWT refresh tokens with `family_id`, `revoked_at`, `replaced_by_hash` for rotation & reuse detection | No | `token_hash` UNIQUE, indexed; `family_id` indexed |
| 8 | `password_reset_tokens` | SHA-256 hashed single-use password reset tokens | No | `token_hash` UNIQUE, indexed |

### 3.2 Operations (`app/models/operations.py` — 10 tables)

| # | Table | Purpose | RLS | Key Constraints & Unique Indexes |
| --- | --- | --- | --- | --- |
| 9 | `branches` | Physical locations with local `timezone`, address, `is_default` | **Yes** | `uq_branch_org_slug (organization_id, slug)` |
| 10 | `service_categories` | Logical service grouping with `sort_order` | **Yes** | `uq_service_cat_org_name (organization_id, name)` |
| 11 | `services` | Bookable/walk-in services (`name_am`, `duration_minutes`, `buffer_minutes`, `price`, `currency`, `capacity`, `ticket_prefix`) | **Yes** | `ck_service_duration (1..480)`, `ck_service_buffer (0..120)`, `ck_service_price (>=0)`, `ck_service_capacity (>=1)` |
| 12 | `staff_profiles` | Staff records (`display_name`, `max_concurrent`, `is_available_now`, optional linked `user_id`) | **Yes** | FKs to `organizations`, `users (SET NULL)`, `branches (SET NULL)` |
| 13 | `service_assignments` | Many-to-many join mapping eligible staff to services | **Yes** | `uq_service_staff (organization_id, service_id, staff_id)` |
| 14 | `working_hours` | Per-branch recurring weekly operating hours (`0=Mon..6=Sun`) | **Yes** | `ck_wh_dow (0..6)`, `ck_wh_time (is_closed OR start_time < end_time)`, `uq_wh_branch_day (organization_id, branch_id, day_of_week)` |
| 15 | `staff_schedules` | Per-staff weekly shifts and break intervals | **Yes** | `ck_ss_dow (0..6)`, `ck_ss_time (is_day_off OR start_time < end_time)`, `uq_ss_staff_day (organization_id, staff_id, day_of_week)` |
| 16 | `schedule_exceptions` | Date-specific closures or custom hours for branches or staff | **Yes** | `exception_date` indexed; optional `branch_id`/`staff_id` |
| 17 | `service_counters` | Service windows/rooms (e.g., `Counter 1`, `Room 3`) | **Yes** | `uq_counter_branch_label (organization_id, branch_id, label)` |
| 18 | `customers` | Minimal customer contact records with `notification_preferences` JSONB and soft-anonymization `is_deleted` | **Yes** | `uq_customer_org_phone (organization_id, phone)`; `phone`, `email` indexed |

### 3.3 Scheduling & Queues (`app/models/scheduling.py` — 7 tables)

| # | Table | Purpose | RLS | Key Constraints & Unique Indexes |
| --- | --- | --- | --- | --- |
| 19 | `appointments` | Time-slot bookings with UTC `start_time`/`end_time`, `reference_code`, opaque `public_token`, lifecycle timestamps | **Yes** | `public_token` UNIQUE; `reference_code` UNIQUE; `ck_appointment_valid_range (end_time > start_time)`; `ck_appointment_positive_duration (duration_minutes > 0)`; **`excl_appointments_no_staff_overlap`** (GiST exclusion constraint) |
| 20 | `appointment_history` | Immutable audit trail of appointment status changes and reschedules (`meta` JSONB) | **Yes** | FK `appointments.id CASCADE` |
| 21 | `queues` | Named queues per branch with `policy`, `max_capacity`, `appointment_priority_weight`, `is_paused`, monotonic `event_seq`, `priority_served_streak` | **Yes** | `uq_queue_org_branch_slug (organization_id, branch_id, slug)` |
| 22 | `queue_daily_counters` | Per-queue, per-local-day atomic sequence counter (`last_number`) | **Yes** | **`uq_queue_daily_counter (queue_id, service_date)`** |
| 23 | `queue_tickets` | Queue entries (`ticket_number`, expiring opaque `public_token`, `source`, `priority_level`, `priority_class`, lifecycle timestamps) | **Yes** | `uq_ticket_queue_day_seq (queue_id, service_date, sequence_number)`; `ck_ticket_priority (0..10)`; `public_token` UNIQUE; `appointment_id` UNIQUE (nullable); partial index `ix_queue_tickets_active_lookup` |
| 24 | `queue_events` | Ordered, zero-PII queue event log keyed by monotonic `sequence_number` | **Yes** | `event_type` indexed; `payload` JSONB |
| 25 | `display_tokens` | Revocable opaque tokens authorizing read-only waiting-room TV displays | **Yes** | `token` UNIQUE, indexed |

### 3.4 Platform, Notifications & Billing (`app/models/platform.py` — 7 tables)

| # | Table | Purpose | RLS | Key Constraints & Unique Indexes |
| --- | --- | --- | --- | --- |
| 26 | `notification_templates` | Custom per-org templates (`organization_id` nullable for global templates) | No | `uq_nt_org_event_ch_lang (organization_id, event_type, channel, language)` |
| 27 | `notifications` | Persistent outbound/in-app notification log with retry state & idempotency | **Yes** | `idempotency_key` UNIQUE, indexed; `status`, `event_type` indexed |
| 28 | `telegram_links` | Verified Telegram `chat_id` links for customers | **Yes** | `uq_telegram_org_customer (organization_id, customer_id)`; `chat_id` indexed |
| 29 | `subscriptions` | One subscription record per organization (`plan`, `status`, `currency`, period dates, `external_provider`) | No | `organization_id` UNIQUE (FK `organizations.id CASCADE`) |
| 30 | `usage_records` | Monthly metered usage counters (e.g., `appointments_monthly`, `period_key` `YYYY-MM`) | **Yes** | `uq_usage_org_metric_period (organization_id, metric, period_key)` |
| 31 | `billing_invoices` | Upgrade/billing invoices with `PENDING` status until confirmed | **Yes** | `invoice_number` UNIQUE |
| 32 | `audit_logs` | Redacted operational/security audit trail (`organization_id` nullable for platform events) | No | `organization_id`, `actor_id`, `action`, `resource_type` indexed; `details` JSONB |

### 3.5 Migration Metadata (1 table)

| # | Table | Purpose |
| --- | --- | --- |
| 33 | `alembic_version` | Tracks the applied Alembic schema revision (`0001_initial_schema`) |

---

## 4. Critical Integrity Constraints & Indexes

### 4.1 Double-Booking Prevention (`excl_appointments_no_staff_overlap`)

Added directly in [0001_initial_schema.py](file:///home/gebre/projects/queueflow/backend/migrations/versions/0001_initial_schema.py) using the `btree_gist` extension:

```sql
ALTER TABLE appointments
ADD CONSTRAINT excl_appointments_no_staff_overlap
EXCLUDE USING gist (
    staff_id WITH =,
    tstzrange(start_time, end_time, '[)') WITH &&
)
WHERE (status IN ('REQUESTED', 'CONFIRMED', 'CHECKED_IN', 'IN_SERVICE'));
```

- Half-open range `'[)'` permits back-to-back appointments (e.g., `10:00–10:30` and `10:30–11:00`).
- Partial `WHERE` predicate allows cancelled, completed, and no-show records to remain for history without blocking the slot.
- Paired with application-level `SELECT ... FROM staff_profiles WHERE id=? FOR UPDATE` locking in [scheduling.py](file:///home/gebre/projects/queueflow/backend/app/services/scheduling.py); if a race still hits the constraint, `IntegrityError` is mapped to `409 DOUBLE_BOOKING_PREVENTED` (or `SLOT_UNAVAILABLE` on reschedule).

### 4.2 Atomic Daily Queue Counters (`uq_queue_daily_counter`)

`queue_daily_counters` enforces uniqueness on `(queue_id, service_date)`. Ticket sequence allocation in [queue_engine.py](file:///home/gebre/projects/queueflow/backend/app/services/queue_engine.py) uses PostgreSQL's atomic upsert:

```sql
INSERT INTO queue_daily_counters (id, organization_id, queue_id, service_date, last_number)
VALUES (:id, :org_id, :queue_id, :service_date, 1)
ON CONFLICT ON CONSTRAINT uq_queue_daily_counter
DO UPDATE SET last_number = queue_daily_counters.last_number + 1
RETURNING last_number;
```

Concurrent walk-ins and appointment check-ins serialize cleanly at the row level and never produce duplicate ticket numbers. `queue_tickets` backs this with `uq_ticket_queue_day_seq (queue_id, service_date, sequence_number)`.

### 4.3 Active Queue Lookup Partial Index

```sql
CREATE INDEX IF NOT EXISTS ix_queue_tickets_active_lookup
ON queue_tickets (queue_id, service_date, status, priority_level DESC, joined_at ASC)
WHERE status IN ('WAITING', 'CALLED', 'SERVING');
```

Keeps active waiting-room queries fast regardless of historical ticket volume.

---

## 5. Row-Level Security (RLS) Policy Design

Migration `0001_initial_schema.py` enables RLS on **21 tenant-scoped tables** (`RLS_TABLES`). Each table receives an identical fail-closed policy:

```sql
ALTER TABLE <table> ENABLE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation_<table> ON <table>
USING (
    NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
    AND organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
)
WITH CHECK (
    NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
    AND organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
);
```

**Operational requirements:**
- PostgreSQL superusers and roles with `BYPASSRLS` bypass RLS policies. To enforce RLS at the database layer in production (and as tested via `queueflow_app` in [dev-local-services.sh](file:///home/gebre/projects/queueflow/scripts/dev-local-services.sh)), run the application using a non-superuser role created with `NOBYPASSRLS`.
- Always set the tenant context inside a transaction via `set_tenant_context(db, org_id)` (`set_config('app.current_org_id', ..., true)`).
- Tables excluded from `RLS_TABLES` (11 application tables):
  - Global/identity/auth tables: `users`, `roles`, `permissions`, `organizations`, `organization_members`, `business_settings`, `refresh_tokens`, `password_reset_tokens`.
  - Nullable-org or cross-org billing/admin tables: `notification_templates`, `subscriptions`, `audit_logs`.

---

## 6. State Machine Enumerations

Defined in [base.py](file:///home/gebre/projects/queueflow/backend/app/models/base.py):

- **AppointmentStatus:** `REQUESTED` → `CONFIRMED`/`CANCELLED`; `CONFIRMED` → `CHECKED_IN`/`IN_SERVICE`/`CANCELLED`/`NO_SHOW`; `CHECKED_IN` → `IN_SERVICE`/`CANCELLED`/`NO_SHOW`; `IN_SERVICE` → `COMPLETED`/`CANCELLED`; `NO_SHOW` → `CHECKED_IN`; terminal: `COMPLETED`, `CANCELLED`.
- **QueueTicketStatus:** `WAITING` → `CALLED`/`SERVING`/`SKIPPED`/`CANCELLED`; `CALLED` → `CALLED` (recall)/`SERVING`/`SKIPPED`/`CANCELLED`/`WAITING`; `SERVING` → `COMPLETED`/`CANCELLED`; `SKIPPED` → `WAITING`/`CALLED`/`CANCELLED`; terminal: `COMPLETED`, `CANCELLED`.
- **QueuePolicy:** `FIFO`, `APPOINTMENT_PRIORITY`, `WEIGHTED_PRIORITY`.
- **TicketSource:** `WALK_IN`, `APPOINTMENT`.
- **SubscriptionPlan:** `FREE`, `STARTER`, `PRO`, `BUSINESS`.
- **SubscriptionStatus:** `TRIALING`, `ACTIVE`, `PAST_DUE`, `SUSPENDED`, `CANCELLED`.

---

## 7. Alembic Migration Strategy

- Configuration: [alembic.ini](file:///home/gebre/projects/queueflow/backend/alembic.ini) and [env.py](file:///home/gebre/projects/queueflow/backend/migrations/env.py), which dynamically sets `sqlalchemy.url` from `settings.database_url` and binds `target_metadata = Base.metadata`.
- Initial revision: `0001_initial_schema` creates extensions (`pgcrypto`, `btree_gist`), invokes `Base.metadata.create_all(bind=bind)`, applies the GiST exclusion constraint and partial index, and enables RLS + policies on all 21 tenant tables.
- Future schema changes should add incremental, reversible Alembic revisions (`alembic revision --autogenerate -m "..."`), reviewing SQL carefully to include `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` and `tenant_isolation_<table>` policies whenever introducing a new tenant-scoped table.
- Apply migrations with `make migrate` (or `cd backend && alembic upgrade head`).
