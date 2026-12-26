# QueueFlow API Specification

Base URL prefix: **`/api/v1`** (configurable via `API_V1_PREFIX`).  
OpenAPI schema: **`/api/v1/openapi.json`**. Interactive Swagger UI (`/docs`) and ReDoc (`/redoc`) are enabled when `APP_ENV != "production"` and disabled in production ([main.py](file:///home/gebre/projects/queueflow/backend/app/main.py)).

---

## 1. Authentication, Cookies, CSRF & Headers

QueueFlow supports **dual authentication** ([deps.py](file:///home/gebre/projects/queueflow/backend/app/api/deps.py)):

1. **Bearer Token (API / CLI / SPA clients):**
   `Authorization: Bearer <access_token>`
   When present, Bearer takes precedence over cookies and **skips CSRF verification**.
2. **HttpOnly Cookies (Browser sessions):**
   Issued on `/auth/register`, `/auth/login`, and `/auth/refresh`:
   - `qf_access_token` (`HttpOnly`, `SameSite=lax`, `Secure=true` in production, 15 min TTL default)
   - `qf_refresh_token` (`HttpOnly`, `SameSite=lax`, `Secure=true` in production, 7 day TTL default)
   - `qf_csrf_token` (`HttpOnly=false` so frontend JS can read it, 7 day TTL default)
   - **CSRF double-submit check:** For cookie-authenticated requests using unsafe HTTP methods (`POST`, `PUT`, `PATCH`, `DELETE`), the client **must** echo the `qf_csrf_token` cookie value in the `X-CSRF-Token` request header. Missing or mismatched tokens return `403 CSRF_FAILED`.

### Tenant Selection Header

- `X-Organization-Id: <uuid>` — Optional header to select which organization context applies when a user belongs to multiple organizations. If omitted, the user's earliest active `OrganizationMember` is used.

### Request Tracing Header

- `X-Request-Id` — Accepted from clients or generated as a UUIDv4 per request and echoed in both the response header and error JSON payloads.

---

## 2. Standard Error Response Shape

All `AppError`, validation (`422`), rate-limit (`429`), and unhandled (`500`) errors return the `ErrorResponse` schema ([common.py](file:///home/gebre/projects/queueflow/backend/app/schemas/common.py)):

```json
{
  "code": "SLOT_UNAVAILABLE",
  "message": "The selected time slot is no longer available. Please choose another time.",
  "details": {},
  "request_id": "c7d0b9b2-6f68-4f61-9d4f-41ef2d907b7a"
}
```

Common error codes: `UNAUTHORIZED` (401), `INVALID_CREDENTIALS` (401), `CSRF_FAILED` (403), `INSUFFICIENT_PERMISSION` (403), `TENANT_ACCESS_DENIED` (403), `PLAN_LIMIT_EXCEEDED` (403), `PLATFORM_ADMIN_REQUIRED` (403), `NOT_FOUND` (404), `QUEUE_EMPTY` (404), `INVALID_DISPLAY_TOKEN` (404), `TICKET_TOKEN_EXPIRED` (404), `CONFLICT` (409), `EMAIL_EXISTS` (409), `DOUBLE_BOOKING_PREVENTED` (409), `QUEUE_PAUSED` (409), `QUEUE_FULL` (409), `TICKET_RACE` (409), `VALIDATION_ERROR` (422), `RATE_LIMITED` (429), `INTERNAL_ERROR` (500).

### Pagination Shape

Paginated endpoints (`GET /customers`, `GET /appointments`) return:

```json
{
  "items": [],
  "total": 42,
  "page": 1,
  "page_size": 25,
  "pages": 2
}
```

---

## 3. Endpoint Reference

All paths below are relative to `/api/v1`.

### 3.1 Health

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | Liveness check (`{"status": "ok", "service": "queueflow-backend"}`) |
| `GET` | `/ready` | Public | Readiness check (`SELECT 1` on PostgreSQL + Redis ping; returns `503` if DB fails, `200` with `redis: "degraded"` if only Redis is down) |

### 3.2 Auth (`/auth`)

Rate limit: `RATE_LIMIT_AUTH` (`20/minute` default) on mutating auth endpoints except `/logout`.

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/auth/register` | Public | Register user. If `business_name` is provided, also provisions Organization, `BusinessSettings`, `OWNER` membership, `FREE` subscription, default `Main Branch`, and `Main Reception` queue. Sets cookies & returns `user`, `access_token`, `csrf_token`, `expires_at` (`201`). |
| `POST` | `/auth/login` | Public | Authenticate with email/password (Argon2id), issue access/refresh/CSRF cookies, record `USER_LOGIN` audit log. |
| `POST` | `/auth/refresh` | Refresh cookie | Rotate `qf_refresh_token` within its `family_id`. Reusing a revoked/expired token revokes the entire token family. |
| `POST` | `/auth/logout` | Cookie (optional) | Revoke stored refresh token and clear all three auth cookies. |
| `GET` | `/auth/me` | Authenticated | Return current user, active org, role, and list of all active organization memberships. |
| `POST` | `/auth/forgot-password` | Public | Create hashed `PasswordResetToken` (1h TTL) if email exists; always returns generic message to prevent enumeration. *Note: outbound email dispatch is not yet wired in this handler.* |
| `POST` | `/auth/reset-password` | Public | Verify unused, unexpired token hash and update Argon2id password hash. |

### 3.3 Organizations (`/organizations`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/organizations` | Authenticated | List all active organizations the user belongs to. |
| `POST` | `/organizations` | Authenticated | Create a new organization with default settings, `OWNER` membership, `FREE` subscription, `Main Branch`, and `Main Reception` queue (`201`). |
| `GET` | `/organizations/{org_id}` | Member or Admin | Fetch organization details. |
| `PATCH` | `/organizations/{org_id}` | `org:update` | Update organization profile fields (name, industry, timezone, currency, language, contact info). |
| `GET` | `/organizations/current/settings` | `org:read` | Fetch `BusinessSettings` (notice minutes, horizon, intervals, booking requirements, `has_provider_credentials`). |
| `PATCH` | `/organizations/current/settings` | `org:update` | Update `BusinessSettings`; encrypts `provider_credentials_json` with Fernet if provided. |
| `GET` | `/organizations/current/team` | `team:read` | List organization members and roles. |
| `POST` | `/organizations/current/team` | `team:manage` | Add existing user or create new user with temporary password and assign role (`201`). |

### 3.4 Branches (`/branches`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/branches` | `branch:read` | List branches in the active organization. |
| `POST` | `/branches` | `branch:manage` | Create branch (`201`). Enforces subscription `max_branches` limit. |
| `GET` | `/branches/{branch_id}` | `branch:read` | Retrieve a single branch. |
| `PATCH` | `/branches/{branch_id}` | `branch:manage` | Update branch metadata or `is_active`. |
| `GET` | `/branches/{branch_id}/working-hours` | `branch:read` | Get weekly working hours (`day_of_week` `0=Mon..6=Sun`). |
| `PUT` | `/branches/{branch_id}/working-hours` | `branch:manage` | Upsert weekly working hours array for the branch. |

### 3.5 Services (`/services`, `/service-categories`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/services` | `service:read` | List services (optional `branch_id` filter includes org-wide services). |
| `POST` | `/services` | `service:manage` | Create service with bilingual `name`/`name_am`, duration, buffer, price, currency, prefix (`201`). |
| `GET` | `/services/{service_id}` | `service:read` | Get single service. |
| `PATCH` | `/services/{service_id}` | `service:manage` | Update service fields. |
| `POST` | `/service-categories` | `service:manage` | Create service category (`name` query param, `201`). |

### 3.6 Staff & Schedules (`/staff`, `/schedule-exceptions`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/staff` | `staff:read` | List staff profiles (optional `branch_id` filter) with assigned `service_ids`. |
| `POST` | `/staff` | `staff:manage` | Create staff profile and `ServiceAssignment` links (`201`). Enforces subscription `max_staff` limit. |
| `GET` | `/staff/{staff_id}` | `staff:read` | Get single staff profile. |
| `PATCH` | `/staff/{staff_id}` | `staff:manage` | Update staff profile, availability flag, or replace `service_ids`. |
| `PUT` | `/staff/{staff_id}/schedule` | `staff:manage` | Upsert weekly `StaffSchedule` items including optional break window. |
| `GET` | `/schedule-exceptions` | `branch:read` | List branch and staff holiday/override exceptions. |
| `POST` | `/schedule-exceptions` | `staff:manage` | Create a closure or custom-hours exception for a date (`201`). |

### 3.7 Counters (`/counters`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/counters` | `queue:read` | List service counters (optional `branch_id` filter). |
| `POST` | `/counters` | `queue:manage` | Create a service counter/room (`201`). Unique label per branch. |

### 3.8 Customers (`/customers`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/customers` | `customer:read` | Paginated customer search (`search`, `page`, `page_size`). Excludes soft-deleted records. |
| `POST` | `/customers` | `customer:manage` | Create customer (`201`). Enforces unique normalized phone per org. |
| `GET` | `/customers/{customer_id}/export` | `customer:manage` | Export customer profile, appointments, and tickets (records `CUSTOMER_DATA_EXPORTED` audit log). |
| `DELETE` | `/customers/{customer_id}` | `customer:manage` | Soft-anonymize customer PII (`full_name="Deleted Customer"`, clears phone/email/notes, sets `is_deleted=True`) while preserving operational history. |

### 3.9 Availability (`/availability`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/availability` | `appointment:read` | Compute available slots for `branch_id`, `service_id`, `date` (required), optional `staff_id`. Staff endpoint passes `enforce_notice=False`. |

### 3.10 Appointments (`/appointments`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/appointments` | `appointment:read` | Paginated list filtered by `branch_id`, `service_id`, `staff_id`, `status`, `date`. |
| `POST` | `/appointments` | `appointment:manage` | Book appointment (`201`) with staff row lock, GiST overlap protection, plan usage metering, notification enqueue, and audit log. |
| `GET` | `/appointments/{appointment_id}` | `appointment:read` | Retrieve appointment details. |
| `PATCH` | `/appointments/{appointment_id}` | `appointment:manage` | Update `notes` and/or transition `status`. |
| `POST` | `/appointments/{appointment_id}/cancel` | `appointment:manage` | Transition to `CANCELLED` with optional `reason` and audit log. |
| `POST` | `/appointments/{appointment_id}/reschedule` | `appointment:manage` | Move appointment to `new_start_time` and optional `new_staff_id`. |
| `POST` | `/appointments/{appointment_id}/check-in` | `appointment:checkin` | Transition appointment to `CHECKED_IN` and issue a priority `APPOINTMENT` queue ticket (`priority_level=2`). |
| `POST` | `/appointments/{appointment_id}/no-show` | `appointment:manage` | Transition appointment to `NO_SHOW`. |

### 3.11 Queues (`/queues`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/queues` | `queue:read` | List queues (optional `branch_id` filter) with live `waiting_count` and `estimated_wait`. |
| `POST` | `/queues` | `queue:manage` | Create queue with policy (`FIFO`, `APPOINTMENT_PRIORITY`, `WEIGHTED_PRIORITY`), prefix, capacity, and weight (`201`). |
| `GET` | `/queues/{queue_id}` | `queue:read` | Get queue details and wait estimate. |
| `GET` | `/queues/{queue_id}/tickets` | `queue:read` | List tickets (defaults to `WAITING`, `CALLED`, `SERVING`; optional `status` filter). |
| `POST` | `/queues/{queue_id}/call-next` | `queue:operate` | Select next ticket per queue policy under `FOR UPDATE` lock, transition to `CALLED`, update anti-starvation streak, and broadcast events. |
| `POST` | `/queues/{queue_id}/pause` | `queue:operate` | Pause queue with optional `reason`; audited and broadcast. |
| `POST` | `/queues/{queue_id}/resume` | `queue:operate` | Resume queue; audited and broadcast. |

### 3.12 Queue Tickets (`/queue-tickets`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `POST` | `/queue-tickets` | `queue:operate` (+ `queue:priority_override` for non-zero priority) | Issue walk-in ticket with atomic daily counter (`201`). Priority overrides are explicitly audited. |
| `GET` | `/queue-tickets/{ticket_id}` | `queue:read` | Fetch ticket details. |
| `POST` | `/queue-tickets/{ticket_id}/call` | `queue:operate` | Call or recall a specific ticket (`CALLED`). |
| `POST` | `/queue-tickets/{ticket_id}/start` | `queue:operate` | Begin serving ticket (`SERVING`). |
| `POST` | `/queue-tickets/{ticket_id}/complete` | `queue:operate` | Complete service (`COMPLETED`). |
| `POST` | `/queue-tickets/{ticket_id}/skip` | `queue:operate` | Skip ticket (`SKIPPED`). |
| `POST` | `/queue-tickets/{ticket_id}/cancel` | `queue:operate` | Cancel ticket (`CANCELLED`). |
| `POST` | `/queue-tickets/{ticket_id}/transfer` | `queue:operate` | Transfer `WAITING`/`CALLED`/`SKIPPED` ticket to `target_queue_id` with a fresh daily sequence number. |

### 3.13 Display Tokens (`/display-tokens`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/display-tokens` | `display:manage` | List display tokens for the active organization. |
| `POST` | `/display-tokens` | `display:manage` | Mint opaque display token and return `/display/{token}` path (`201`). |
| `POST` | `/display-tokens/{token_id}/revoke` | `display:manage` | Deactivate and revoke a display token immediately. |

### 3.14 Public (`/public`)

No authentication required. Rate-limited with `RATE_LIMIT_PUBLIC_QUEUE` (`60/minute`) or `RATE_LIMIT_PUBLIC_BOOKING` (`30/minute`).

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/public/businesses/{slug}` | Public business profile, active branches, online-bookable services, and active staff (names/titles only). |
| `GET` | `/public/availability` | Available slots for `business_slug`, `branch_id`, `service_id`, `date`, optional `staff_id` with `enforce_notice=True`. |
| `POST` | `/public/appointments` | Public online booking (`201`). Returns minimal confirmation (`reference_code`, `public_token`, service/branch/staff/time). |
| `GET` | `/public/appointments/{public_token}` | Lookup appointment summary by opaque `public_token` (no customer phone/email exposed). |
| `GET` | `/public/queue-tickets/{token}` | Live queue position and approximate wait estimate by expiring opaque `public_token`. Zero PII exposed. |
| `GET` | `/public/displays/{display_token}` | Strictly anonymized waiting-room TV snapshot (`serving`, `recently_called`, `waiting_numbers` up to 12, `waiting_count`, `estimated_wait`). |

### 3.15 Dashboard & Analytics (`/dashboard`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/dashboard/overview` | `appointment:read` | Same-day metrics, staff utilization %, upcoming appointments (up to 12), and live queue snapshot (up to 15). Optional `branch_id`, `date`. |
| `GET` | `/dashboard/analytics` | `analytics:read` | Date-range report (defaults to last 14 days): wait/service averages, median wait, abandonment rate, completion rate, no-show rate, metric definitions, peak hours histogram, daily trends, service demand, and branch performance. |

### 3.16 Notifications (`/notifications`, `/notification-templates`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/notifications` | `notification:read` | List recent notifications (`limit`, default `50`, max `200`). |
| `GET` | `/notification-templates` | `notification:read` | Return custom organization templates and built-in bilingual (`en`/`am`) defaults. |
| `PUT` | `/notification-templates` | `notification:manage` | Upsert custom template for `(event_type, channel, language)`. |

### 3.17 Billing (`/billing`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/billing` | `billing:read` | Return active subscription, enforced plan limits, current monthly appointment usage, `PLAN_CATALOG`, and up to 20 recent invoices. |
| `POST` | `/billing/upgrade-request` | `billing:manage` | Create a `PENDING` `BillingInvoice` and return provider checkout response (`201`). Default `UnconfiguredPaymentProvider` returns `configured: false`, `status: "REQUIRES_PROVIDER_CONFIGURATION"`. |

### 3.18 Audit Logs (`/audit-logs`)

| Method | Path | Auth / Permission | Description |
| --- | --- | --- | --- |
| `GET` | `/audit-logs` | `audit:read` | List redacted tenant audit logs (`limit`, default `50`, max `200`). |

### 3.19 Platform Admin (`/admin`)

Requires `user.is_platform_admin == True` (`403 PLATFORM_ADMIN_REQUIRED` otherwise).

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/admin/businesses` | List all organizations across the platform. |
| `GET` | `/admin/subscriptions` | List all tenant subscriptions with organization names. |
| `GET` | `/admin/audit-logs` | Cross-tenant redacted audit log stream (`limit`, default `100`, max `500`). |
| `GET` | `/admin/system-health` | DB check, Redis status, total organization count, total user count. |

### 3.20 WebSockets (`/ws`)

| Protocol / Path | Auth | Channel & Behavior |
| --- | --- | --- |
| `WS /api/v1/ws/branch/{branch_id}?token=<jwt>` | Query param `token` **or** `qf_access_token` cookie; requires active org membership (or platform admin) | Subscribes to `org:{org_id}:branch:{branch_id}`. Sends `CONNECTED` on open, `heartbeat` every 30s of inactivity, responds `pong` to `"ping"`. Close codes: `4401` Unauthorized, `4403` Forbidden, `4404` Branch not found. |
| `WS /api/v1/ws/display/{display_token}` | Active, unrevoked opaque `DisplayToken` | Subscribes to `display:branch:{branch_id}`. Sends initial `DISPLAY_SNAPSHOT` (zero PII) immediately on connect, then forwards real-time updates + 30s `heartbeat`. Close code: `4404` Invalid/revoked token. |

## Added Endpoints (End-to-End Hardening)

- `POST /api/v1/public/appointments/{public_token}/cancel` — Customer self-service cancellation using opaque appointment token.
- `GET /api/v1/dashboard/analytics/export` — CSV export of daily appointments, walk-ins, and completions (`ANALYTICS_READ`).
- `GET /api/v1/staff/{staff_id}/schedule` — Read weekly staff schedule (`STAFF_READ`).
- `DELETE /api/v1/schedule-exceptions/{exception_id}` — Remove a schedule exception (`STAFF_MANAGE`).
- `POST /api/v1/telegram/link` — Link a verified Telegram chat ID to a customer (`CUSTOMER_MANAGE`).
- `POST /api/v1/telegram/webhook` — Official Telegram Bot API webhook verified by `X-Telegram-Bot-Api-Secret-Token` supporting `/start <org_id>:<customer_id>`.
- `PATCH /api/v1/admin/businesses/{org_id}/status` — Platform admin organization suspend/activate with audit record.
- `GET /api/v1/admin/invoices` & `POST /api/v1/admin/invoices/{invoice_id}/confirm` — Platform admin invoice review and explicit payment confirmation with audit record.
