# QueueFlow Security Model

This document details the threat model, implemented security controls, operational hardening notes, and data-minimization posture directly grounded in the QueueFlow backend and infrastructure code.

> **Clinic / Healthcare Data Minimization Notice:** QueueFlow supports clinics and service centers for *appointment scheduling and waiting-room queue management* only. It is **not** an electronic health record (EHR) system and **does not claim medical or regulatory compliance certifications** (such as HIPAA, GDPR certification, ISO 27001, or SOC 2). By design, the `Customer` model stores minimal contact fields (`full_name`, `phone`, `email`, `preferred_language`, `notification_preferences`, `consent_marketing`, optional operational `notes`) and does not collect medical diagnoses or prescriptions by default. Operators should instruct staff never to enter protected health information into free-text `notes` fields.

---

## 1. Threat Model

| Threat | Impact | Primary Mitigations Implemented |
| --- | --- | --- |
| Cross-tenant data leak (IDOR / forgotten `WHERE` clause) | Tenant A reads or mutates Tenant B records | App-layer membership check (`get_auth_context`), explicit `organization_id` filters, and fail-closed PostgreSQL RLS (`set_config('app.current_org_id', ..., true)`) on 21 tenant tables |
| Credential stuffing / offline hash cracking | Account takeover | Argon2id hashing (`time_cost=3`, `memory_cost=65536`, `parallelism=4`), Nginx + SlowAPI rate limiting |
| Session theft / CSRF on browser cookies | Unauthorized state changes | `HttpOnly` access/refresh cookies, `SameSite=lax`, `Secure=true` in production, CSRF double-submit verification on unsafe methods |
| Refresh token interception / replay | Persistent unauthorized session | SHA-256 hashed refresh tokens in DB, rotation on every `/refresh`, `family_id` revocation on reuse detection |
| Double-booking / queue number collision under concurrency | Operational corruption | `SELECT ... FOR UPDATE` row locks, `excl_appointments_no_staff_overlap` (`btree_gist`), atomic `ON CONFLICT DO UPDATE` daily counters |
| PII exposure on public displays or ticket URLs | Privacy breach in waiting rooms | Zero-PII `display:branch:{id}` WebSocket payloads, minimal `build_public_display_snapshot()`, opaque expiring `QueueTicket.public_token` |
| Enumeration of customers, tickets, or accounts | Scraping / reconnaissance | UUID primary keys, `secrets.token_urlsafe` opaque public tokens, generic `/forgot-password` response |
| Secret leakage in database or logs | Credential compromise | Fernet encryption for `encrypted_provider_credentials`, structured JSON log redaction, audit detail redaction |
| Privilege escalation / unauthorized priority jump | Abuse of queue or admin actions | Explicit RBAC `Permission` checks (`ROLE_PERMISSIONS` matrix), `queue:priority_override` gate + audit log, `is_platform_admin` check on `/admin/*` |

---

## 2. Implemented Security Controls

### 2.1 Password Hashing (`Argon2id`)
In [crypto.py](file:///home/gebre/projects/queueflow/backend/app/security/crypto.py), passwords are hashed via `argon2-cffi`'s `PasswordHasher` (Argon2id default):
- `time_cost = 3`
- `memory_cost = 65536` (64 MiB)
- `parallelism = 4`
- `hash_len = 32`, `salt_len = 16`
- A `needs_rehash()` helper is available for future parameter upgrades.

### 2.2 Dual Authentication & HttpOnly Cookies
- Access tokens: HS256 JWT (`type: "access"`, `jti`, `sub`, `iat`, `exp`, optional `org_id`, `role`, `is_platform_admin`), default TTL `15` minutes.
- Refresh tokens: HS256 JWT (`type: "refresh"`, `fid`, `jti`, `sub`, `iat`, `exp`), default TTL `7` days.
- Cookies set in [auth.py](file:///home/gebre/projects/queueflow/backend/app/api/v1/auth.py):
  - `qf_access_token`: `HttpOnly=True`, `SameSite=lax`, `Secure=COOKIE_SECURE` (`true` in production).
  - `qf_refresh_token`: `HttpOnly=True`, `SameSite=lax`, `Secure=COOKIE_SECURE`.
  - `qf_csrf_token`: `HttpOnly=False` (readable by frontend JS to populate `X-CSRF-Token`).

### 2.3 CSRF Double-Submit Protection
In [deps.py](file:///home/gebre/projects/queueflow/backend/app/api/deps.py), `_verify_csrf_if_cookie()` runs on every cookie-authenticated request using a state-changing method (`POST`, `PUT`, `PATCH`, `DELETE`):
- Requires both `qf_csrf_token` cookie and `X-CSRF-Token` header to be present and equal.
- Requests authenticated with `Authorization: Bearer <token>` bypass CSRF checks because browsers do not attach `Authorization` headers automatically.

### 2.4 Refresh Token Rotation & Reuse Detection
- Raw refresh tokens are **never** stored in PostgreSQL; only SHA-256 digests (`hash_token()`) are stored in `refresh_tokens`.
- Every `POST /api/v1/auth/refresh` marks the presented token `revoked_at = now`, records `replaced_by_hash`, and mints a new token in the same `family_id`.
- If a revoked, expired, or replaced token is presented again, all unrevoked tokens sharing that `family_id` are immediately revoked (`revoked_at = now`) and `401` is returned.

### 2.5 Multi-Tenant Isolation & PostgreSQL RLS
- `get_auth_context()` validates active `OrganizationMember` membership for the requested `X-Organization-Id` (or default first active membership) and binds the transaction-local GUC via `SELECT set_config('app.current_org_id', :org_id, true)`.
- Migration [0001_initial_schema.py](file:///home/gebre/projects/queueflow/backend/migrations/versions/0001_initial_schema.py) enables RLS with fail-closed `USING` and `WITH CHECK` policies on all 21 tenant tables (`RLS_TABLES`).
- **Deployment requirement:** Application connections must use a PostgreSQL role without `SUPERUSER` and without `BYPASSRLS` (`NOBYPASSRLS`) for database-layer RLS enforcement to take effect.

### 2.6 RBAC & Tenant Authorization
Defined in [rbac.py](file:///home/gebre/projects/queueflow/backend/app/security/rbac.py) with 6 roles and 27 granular permissions:

| Role | Scope Summary |
| --- | --- |
| `OWNER` | All 27 permissions including `org:delete` and `billing:manage` |
| `ADMIN` | All permissions except `org:delete` |
| `MANAGER` | Operations, team read, scheduling, queue management/priority override, analytics, notifications, audit read, displays (no `org:update`/`org:delete`/`billing:*`/`team:manage`) |
| `RECEPTIONIST` | Read org/branch/service/staff, manage customers & appointments, check-in, operate queues, read notifications |
| `SERVICE_PROVIDER` | Read org/branch/service/staff/customers/appointments, check-in, read/operate queues |
| `VIEWER` | Read-only org/branch/service/staff/appointments/queues/analytics |

Platform administration routes (`/api/v1/admin/*`) are separately gated by `require_platform_admin` checking `User.is_platform_admin`.

### 2.7 Opaque Tokens & Zero-PII Public Displays
- All public links use `secrets.token_urlsafe()` opaque tokens (never sequential integers):
  - `Appointment.public_token`: 24 bytes (~32 chars)
  - `QueueTicket.public_token`: 24 bytes, **expires** after `PUBLIC_TICKET_TTL_HOURS` (default `48` hours)
  - `DisplayToken.token`: 24 bytes, explicitly revocable via `POST /api/v1/display-tokens/{id}/revoke`
- `build_public_display_snapshot()` and `_record_queue_event()` never include customer names, phone numbers, emails, or appointment notes.
- `GET /api/v1/public/queue-tickets/{token}` returns only ticket number, status, queue/branch/service/counter labels, `people_ahead`, approximate wait estimate, timestamps, and `event_seq`.

### 2.8 Encryption at Rest (Fernet)
- `BusinessSettings.encrypted_provider_credentials` is encrypted via `cryptography.fernet.Fernet` (`encrypt_secret`/`decrypt_secret` in [crypto.py](file:///home/gebre/projects/queueflow/backend/app/security/crypto.py)).
- API responses expose only `"has_provider_credentials": true|false`, never plaintext credentials.
- **Important production note:** If `ENCRYPTION_KEY` is omitted, `_get_fernet()` falls back to deriving a deterministic key via `SHA-256(SECRET_KEY)`. Always generate and set an explicit `ENCRYPTION_KEY` in production (`validate_production_secrets()` currently checks `SECRET_KEY` and `COOKIE_SECURE`, not `ENCRYPTION_KEY`).

### 2.9 Structured Log Redaction
[logging.py](file:///home/gebre/projects/queueflow/backend/app/core/logging.py) emits JSON logs to `stdout` and sanitizes messages, exception tracebacks, and `extra_fields`:
- Regex redaction for `password|secret|token|authorization|cookie|api_key|email|phone=...` and `Bearer <value>`.
- Recursive dictionary key redaction (`_SENSITIVE_KEYS`: `password`, `password_hash`, `secret`, `secret_key`, `token`, `access_token`, `refresh_token`, `csrf_token`, `authorization`, `cookie`, `api_key`, `phone`, `phone_number`, `email`, `encryption_key`, `telegram_bot_token`).
- `record_audit_log()` also applies `redact_dict()` before persisting `AuditLog.details`.

### 2.10 Multi-Layer Rate Limiting
- **Application layer (SlowAPI in [rate_limit.py](file:///home/gebre/projects/queueflow/backend/app/core/rate_limit.py)):** keyed by client IP (`get_remote_address`), disabled only when `APP_ENV=testing`:
  - `RATE_LIMIT_DEFAULT`: `240/minute`
  - `RATE_LIMIT_AUTH`: `20/minute`
  - `RATE_LIMIT_PUBLIC_BOOKING`: `30/minute`
  - `RATE_LIMIT_PUBLIC_QUEUE`: `60/minute`
- **Edge layer (Nginx in [nginx.conf](file:///home/gebre/projects/queueflow/infrastructure/nginx/nginx.conf)):**
  - `/api/v1/auth/`: `5r/s`, `burst=10 nodelay`
  - `/api/`: `30r/s`, `burst=60 nodelay`

### 2.11 Audit Logging & Security Headers
- Recorded security/operational actions include: `ORG_REGISTERED`, `ORG_CREATED`, `ORG_UPDATED`, `SETTINGS_UPDATED`, `TEAM_MEMBER_ADDED`, `USER_LOGIN`, `BRANCH_CREATED`, `STAFF_CREATED`, `CUSTOMER_DATA_EXPORTED`, `CUSTOMER_DELETED`, `APPOINTMENT_CREATED`, `APPOINTMENT_CANCELLED`, `QUEUE_PAUSED`, `QUEUE_RESUMED`, `QUEUE_PRIORITY_OVERRIDDEN`, `DISPLAY_TOKEN_CREATED`, `DISPLAY_TOKEN_REVOKED`.
- Backend middleware adds `X-Request-Id`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`.
- Nginx adds `server_tokens off`, `client_max_body_size 5m`, `Permissions-Policy: geolocation=(), microphone=(), camera=()`, and `Content-Security-Policy`.
- Next.js sets `poweredByHeader: false` plus `X-Content-Type-Options`, `X-Frame-Options`, and `Referrer-Policy`.
- Interactive OpenAPI docs (`/docs`, `/redoc`) are disabled when `APP_ENV=production`.
- Production startup calls `settings.validate_production_secrets()` and refuses to boot if `SECRET_KEY` is shorter than 32 chars, contains `dev-only`/`CHANGE_ME`, or if `COOKIE_SECURE` is `false`.
- Demo seeding ([seed.py](file:///home/gebre/projects/queueflow/backend/app/core/seed.py)) raises `RuntimeError` if `APP_ENV=production`.

---

## 3. Known Gaps & Hardening Recommendations

1. **Password reset email delivery:** `POST /api/v1/auth/forgot-password` generates and stores the hashed `PasswordResetToken` but does not yet enqueue an outbound email notification.
2. **Explicit `ENCRYPTION_KEY` enforcement:** Add a check in `validate_production_secrets()` so production requires a dedicated Fernet `ENCRYPTION_KEY` rather than falling back to a `SECRET_KEY`-derived key.
3. **Database app role:** The default `docker-compose.yml` connects `backend` using `POSTGRES_USER` (which is the database superuser created by the official Postgres image). For strict DB-level RLS enforcement in production, provision a dedicated `NOBYPASSRLS` runtime role (as done in `scripts/dev-local-services.sh`) and run migrations with a separate owner role.
4. **TLS configuration in Nginx:** See [DEPLOYMENT.md](file:///home/gebre/projects/queueflow/docs/DEPLOYMENT.md) — `nginx.conf` ships with port `80` only and requires adding a `listen 443 ssl;` server block with real certificates before public exposure.
