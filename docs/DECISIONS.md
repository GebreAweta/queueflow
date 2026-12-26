# Architecture Decision Records (ADRs)

This document captures the key technical decisions made in QueueFlow's implementation, along with their context, rationale, and trade-offs.

---

## ADR-001: PostgreSQL GiST Exclusion Constraint for Double-Booking Prevention

- **Status:** Accepted (implemented in [0001_initial_schema.py](file:///home/gebre/projects/queueflow/backend/migrations/versions/0001_initial_schema.py) and [scheduling.py](file:///home/gebre/projects/queueflow/backend/app/services/scheduling.py))
- **Context:** Application-level "check-then-insert" overlap checks are vulnerable to TOCTOU race conditions when multiple customers or staff book the same staff member simultaneously.
- **Decision:** Enable PostgreSQL `btree_gist` and enforce:
  ```sql
  ALTER TABLE appointments
  ADD CONSTRAINT excl_appointments_no_staff_overlap
  EXCLUDE USING gist (
      staff_id WITH =,
      tstzrange(start_time, end_time, '[)') WITH &&
  )
  WHERE (status IN ('REQUESTED', 'CONFIRMED', 'CHECKED_IN', 'IN_SERVICE'));
  ```
  Combine this with `SELECT ... FROM staff_profiles WHERE id = ? FOR UPDATE` in application transactions and translate `IntegrityError` to `409 DOUBLE_BOOKING_PREVENTED`.
- **Consequences:**
  - Double-booking is mathematically impossible at the database layer, even across horizontally scaled API workers or direct SQL writes.
  - Half-open intervals `'[)'` allow contiguous back-to-back bookings.
  - Partial `WHERE` clause preserves cancelled, completed, and no-show rows without blocking time slots.
  - Requires PostgreSQL with `btree_gist` (cannot run on SQLite for integration tests).

---

## ADR-002: Atomic Daily Queue Counters via `INSERT ... ON CONFLICT DO UPDATE RETURNING`

- **Status:** Accepted (implemented in [queue_engine.py](file:///home/gebre/projects/queueflow/backend/app/services/queue_engine.py))
- **Context:** Waiting-room ticket numbers reset daily per queue in the branch's local timezone (e.g., `A-001`, `A-002`). Using `MAX(sequence_number) + 1` or Redis `INCR` risks duplicate ticket numbers under concurrency or drift if Redis restarts/flushes.
- **Decision:** Maintain a dedicated `queue_daily_counters` table with `UNIQUE (queue_id, service_date)` (`uq_queue_daily_counter`). Allocate sequences atomically in PostgreSQL using `pg_insert(QueueDailyCounter)...on_conflict_do_update(...).returning(QueueDailyCounter.last_number)`. Back it with `uq_ticket_queue_day_seq` on `queue_tickets`.
- **Consequences:**
  - Zero duplicate ticket numbers under concurrent walk-in creation and appointment check-ins.
  - Sequence state is durable and transactionally rolled back if ticket insertion fails (no Redis drift).
  - Row lock contention is scoped strictly to a single `(queue_id, service_date)` row for a sub-millisecond upsert.

---

## ADR-003: Transaction-Scoped PostgreSQL RLS Using `set_config(..., true)`

- **Status:** Accepted (implemented in [database.py](file:///home/gebre/projects/queueflow/backend/app/core/database.py) and [0001_initial_schema.py](file:///home/gebre/projects/queueflow/backend/migrations/versions/0001_initial_schema.py))
- **Context:** SQLAlchemy pools connections across requests belonging to different tenants. Setting a session-level PostgreSQL GUC (`SET app.current_org_id = ...`) risks leaking Tenant A's context to Tenant B on pooled connection reuse if an exception skips cleanup.
- **Decision:** Call `SELECT set_config('app.current_org_id', :org_id, true)` (`is_local => true`) inside `set_tenant_context()`. Apply fail-closed RLS policies on all 21 tenant-scoped operational tables so empty/unset `app.current_org_id` returns zero rows and rejects writes for non-bypass roles.
- **Consequences:**
  - PostgreSQL automatically clears the tenant variable at transaction commit or rollback, preventing cross-request leakage.
  - Acts as a defense-in-depth safety net behind explicit ORM `organization_id` filters.
  - Requires running the app with a `NOBYPASSRLS` PostgreSQL role in production to enforce policies at the DB layer.
  - Global/identity/nullable-org tables (`users`, `organizations`, `organization_members`, `notification_templates`, `subscriptions`, `audit_logs`, etc.) stay outside `RLS_TABLES` and are guarded by application authorization.

---

## ADR-004: Dual Cookie + Bearer Authentication with Double-Submit CSRF

- **Status:** Accepted (implemented in [deps.py](file:///home/gebre/projects/queueflow/backend/app/api/deps.py) and [auth.py](file:///home/gebre/projects/queueflow/backend/app/api/v1/auth.py))
- **Context:** Browser clients benefit from `HttpOnly` cookies (immune to XSS `localStorage` exfiltration), while API clients, automated tests, and non-browser integrations need standard `Authorization: Bearer <jwt>` headers.
- **Decision:** Support both simultaneously. `Authorization: Bearer` takes precedence and skips CSRF checks. Cookie-authenticated requests store `qf_access_token` and `qf_refresh_token` as `HttpOnly`, `SameSite=lax`, `Secure` (production) cookies alongside a JS-readable `qf_csrf_token` cookie, enforcing exact `X-CSRF-Token` header match on `POST`/`PUT`/`PATCH`/`DELETE`. Pair with rotating hashed refresh tokens and `family_id` reuse detection.
- **Consequences:**
  - Protects browser users from both XSS token theft and CSRF attacks.
  - Keeps REST integrations and WebSocket clients simple via Bearer JWTs.
  - Adds slight client complexity for cookie-mode SPAs (must read `qf_csrf_token` cookie and attach `X-CSRF-Token` header).

---

## ADR-005: Weighted Priority Anti-Starvation Queue Policy

- **Status:** Accepted (implemented in [queue_engine.py](file:///home/gebre/projects/queueflow/backend/app/services/queue_engine.py))
- **Context:** Pure `FIFO` queues fail to honor booked appointments arriving on time, whereas strict `APPOINTMENT_PRIORITY` queues can starve walk-in customers indefinitely during busy periods with continuous appointment arrivals.
- **Decision:** Support three selectable policies per queue (`FIFO`, `APPOINTMENT_PRIORITY`, `WEIGHTED_PRIORITY`). Under `WEIGHTED_PRIORITY`, partition waiting tickets into a priority group (`priority_level > 0` or `source == APPOINTMENT`) and a normal walk-in group. Track `queues.priority_served_streak` persistently under row lock: after serving `appointment_priority_weight` consecutive priority tickets (default `2`), the next call promotes a waiting walk-in ticket and resets the streak to `0`.
- **Consequences:**
  - Balances SLA expectations for pre-booked/priority customers with bounded worst-case wait times for walk-ins.
  - Deterministic ordering is shared between `call_next_ticket()`, `build_public_display_snapshot()`, and `get_public_queue_ticket()` so displayed order matches actual call order.

---

## ADR-006: Provider-Agnostic Notification & Payment Adapters

- **Status:** Accepted (implemented in [notifications/service.py](file:///home/gebre/projects/queueflow/backend/app/notifications/service.py) and [billing.py](file:///home/gebre/projects/queueflow/backend/app/services/billing.py))
- **Context:** Target deployments include Ethiopian and international businesses with varying SMTP servers, local SMS aggregators, Telegram bots, and payment gateways. Hardcoding a single vendor would block portability and risk failing silently or faking integrations.
- **Decision:** Define abstract base classes (`NotificationAdapter`, `PaymentProvider`). Ship:
  - `DevLocalAdapter` (explicitly logs JSONL files to `notifications_dev_outbox/` without pretending messages were sent externally).
  - `SMTPEmailAdapter`, `TelegramBotAdapter`, and `GenericHTTPsmsAdapter` (configurable via env vars).
  - `UnconfiguredPaymentProvider` (creates `PENDING` invoices and explicitly returns `configured: false`, `status: "REQUIRES_PROVIDER_CONFIGURATION"`).
- **Consequences:**
  - No fake "payment succeeded" or phantom external delivery claims.
  - Adding a real payment provider or local SMS gateway requires implementing a single subclass without altering core scheduling, queue, or billing logic.

---

## ADR-007: Zero-PII Public Waiting-Room Displays & Expiring Opaque Ticket Links

- **Status:** Accepted (implemented in [queue_engine.py](file:///home/gebre/projects/queueflow/backend/app/services/queue_engine.py), [public.py](file:///home/gebre/projects/queueflow/backend/app/api/v1/public.py), and [ws.py](file:///home/gebre/projects/queueflow/backend/app/api/v1/ws.py))
- **Context:** Waiting-room TVs are visible to everyone in a physical lobby, and self-service mobile queue links may be forwarded or shoulder-surfed. Showing customer names, phones, emails, or appointment reasons creates unacceptable privacy exposure (especially for clinics).
- **Decision:**
  - Waiting-room displays authenticate using revocable opaque `DisplayToken` records (`POST /api/v1/display-tokens`) and subscribe to a dedicated `display:branch:{branch_id}` Redis channel.
  - Queue event payloads written to `queue_events` and broadcast on Redis exclude all PII by construction (`ticket_number`, `status`, `priority_class`, `counter_label`, `estimated_wait_minutes` only).
  - Mobile ticket lookups use high-entropy `QueueTicket.public_token` values that expire after `PUBLIC_TICKET_TTL_HOURS` (default `48` hours) and return zero PII.
- **Consequences:**
  - Safe for unattended lobby screens without risking bystander disclosure.
  - Compromised TV URLs can be instantly invalidated via `POST /api/v1/display-tokens/{id}/revoke` without affecting staff sessions.
  - Wait estimates are explicitly flagged `"is_estimate": true` with `range_min_minutes`/`range_max_minutes` to avoid misleading exact-time promises.
