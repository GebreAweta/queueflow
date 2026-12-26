# QueueFlow Production-Readiness QA & Security Audit Report

**Date:** 2026-12-26
**Commit:** `93061a2` (`main`) + QA security & validation fixes (uncommitted working tree)
**Environment:** Kali GNU/Linux Rolling `2026.3`, Python `3.14.10`, Node `v24.21.0`, PostgreSQL `18.6`, Redis `8.0.6`
**Frontend URL:** `http://127.0.0.1:3000` (Next.js `15.5.31` production build)
**Backend URL:** `http://127.0.0.1:8000` (FastAPI / Uvicorn, Alembic `0001_initial_schema (head)`)

---

## 1. Executive Verdict

**Classification: CONDITIONAL PRODUCTION READY (code & local stack pass; external deployment config required)**

All core appointment, queue, real-time WebSocket, authentication/CSRF, RBAC, PostgreSQL integrity, concurrency, and multi-tenant isolation checks pass with **zero unresolved CRITICAL or HIGH security defects** in the application code. Before public internet deployment, external infrastructure actions listed in Section 8 (TLS certificates, strong `.env` secrets including `ENCRYPTION_KEY`, `NOBYPASSRLS` runtime DB role, and live notification/payment provider credentials) must be configured.

---

## 2. Environment Status

| Component | Status | Detail |
|---|---|---|
| Frontend (`127.0.0.1:3000`) | Healthy (`200`) | Next.js `15.5.31`, 35/35 static/dynamic routes compiled and returning HTTP `200` |
| Backend (`127.0.0.1:8000`) | Healthy (`ready`) | `/api/v1/ready` reports `database: ok`, `redis: ok`; `71` OpenAPI paths |
| PostgreSQL 18 (`127.0.0.1:54329`) | Healthy | `btree_gist` & `pgcrypto` active; `excl_appointments_no_staff_overlap` enforced; RLS on 21 tables |
| Redis 8 (`127.0.0.1:63799`) | Healthy (`PONG`) | Pub/sub fan-out verified across authenticated & public display WebSockets |
| Docker Compose | Validated w/ caveats | `docker compose config --quiet` properly rejects missing `POSTGRES_PASSWORD` and missing `.env` (no insecure defaults) |
| Secrets Hygiene | Clean | No `.env` committed; demo credentials not printed in logs/reports |

---

## 3. Test Execution Summary

| Suite | File | Executed | Passed | Failed | Skipped |
|---|---|---:|---:|---:|---:|
| Core Backend & Integration | `backend/tests/test_queueflow.py` | 18 | 18 | 0 | 0 |
| QA Security, RBAC, Concurrency & Perf | `tests/api/test_security_audit.py` | 5 | 5 | 0 | 0 |
| Live HTTP / WS / Redis / Chromium E2E | `tests/e2e_live.py` | 5 groups (35 routes) | 5 | 0 | 0 |
| Interactive Chromium Login & Dashboard | CDP script | 3 flows | 3 | 0 | 0 |
| PostgreSQL Backup Verification | `scripts/backup-postgres.sh` | 1 | 1 | 0 | 0 |
| **Total Automated Checks** | | **32** | **32** | **0** | **0** |

*Note on Playwright CLI:* Kali's apt-packaged Python `playwright` driver references a missing `/usr/share/nodejs/playwright/cli.js`. Browser E2E tests therefore execute directly against the preinstalled headless Chromium binary via Chrome DevTools Protocol (`tests/e2e_live.py`), verifying real React hydration, DOM rendering, cookie/CSRF authentication, and zero runtime JavaScript exceptions.

---

## 4. Security Findings & Defects Fixed

### Fixed During This Audit

| ID | Severity | Finding Title | Affected Component | Reproduction & Impact | Remediation Applied | Regression Test |
|---|---|---|---|---|---|---|
| SEC-01 | **HIGH** | Cross-tenant `customer_id` injection on walk-in ticket creation | `backend/app/api/v1/queues.py` (`POST /api/v1/queue-tickets`) | Tenant A could supply Tenant B's `customer_id`, linking the foreign customer and exposing their full name in the ticket response via `db.get(Customer, ...)`. | Validate `Customer.organization_id == ctx.org_id` and `is_deleted == False` before linking; return `404` otherwise. | `tests/api/test_security_audit.py::test_cross_tenant_injection_regressions` |
| SEC-02 | **HIGH** | Cross-tenant `branch_id` injection on service/staff updates | `backend/app/api/v1/business.py` (`PATCH /services/{id}`, `PATCH /staff/{id}`) | Updating a service or staff record accepted any `branch_id` UUID without checking ownership in `ctx.org_id`. | Verify `Branch.organization_id == ctx.org_id` on updates; return `404` otherwise. | `tests/api/test_security_audit.py::test_cross_tenant_injection_regressions` |
| SEC-03 | **HIGH** | Cross-tenant `counter_id`/`staff_id` injection on ticket call/start | `backend/app/api/v1/queues.py` (`POST /queue-tickets/{id}/call`, `/start`) | Passing Tenant B's `counter_id` on `/call` could attach and expose the foreign counter label in the response. | Reuse `_validate_staff_and_counter(db, ctx.org_id, payload)` on both endpoints. | `tests/api/test_security_audit.py::test_cross_tenant_injection_regressions` |
| SEC-04 | **HIGH** | Role escalation via team invitation | `backend/app/api/v1/organizations.py` (`POST /organizations/current/team`) | An `ADMIN` holding `TEAM_MANAGE` could invite a user with the `OWNER` role. | Restrict granting `RoleName.OWNER` to `OWNER` or platform admin; return `403 ROLE_ESCALATION_DENIED`. | `tests/api/test_security_audit.py::test_role_escalation_viewer_and_admin_boundaries` |
| BUG-05 | **MEDIUM** | Unhandled `500` on Pydantic `Decimal` validation error | `backend/app/main.py` (`validation_error_handler`) | Submitting negative `price` (`"-5"`) to `POST /api/v1/services` raised `TypeError: Object of type Decimal is not JSON serializable` instead of HTTP `422`. | Wrap `exc.errors()` with `fastapi.encoders.jsonable_encoder(...)`. | `tests/api/test_security_audit.py::test_owasp_sqli_xss_password_policy_and_headers` |
| SEC-06 | **MEDIUM** | Unvalidated `branch_id` filter on analytics/overview/working-hours | `backend/app/api/v1/platform.py`, `backend/app/api/v1/business.py` | Supplying a foreign `branch_id` silently returned empty data instead of denying access. | Added `_verify_branch_ownership()` and explicit `Branch.organization_id == ctx.org_id` check returning `404`. | `tests/api/test_security_audit.py::test_cross_tenant_injection_regressions` |
| SEC-07 | **LOW** | Missing `Permissions-Policy` & `X-Permitted-Cross-Domain-Policies` on direct API responses | `backend/app/main.py` | Headers were present in Nginx config only, not when hitting FastAPI directly. | Added both headers in FastAPI security middleware. | `tests/api/test_security_audit.py::test_owasp_sqli_xss_password_policy_and_headers` |

### Informational Observations (No Code Defect)

| ID | Severity | Title | Detail & Mitigation |
|---|---|---|---|
| INFO-01 | **INFORMATIONAL** | CORS `access-control-allow-credentials: true` on disallowed origins | Starlette's `CORSMiddleware` omits `Access-Control-Allow-Origin` for unknown origins (`https://evil.example`), so browsers block cross-origin reads, even though `allow-credentials` is still echoed. |
| INFO-02 | **INFORMATIONAL** | Third-party deprecation warnings | `slowapi` (12 warnings on `asyncio.iscoroutinefunction` in Python 3.14) and `alembic` (`path_separator`) emit harmless deprecation warnings during pytest. |
| INFO-03 | **INFORMATIONAL** | Dev `next start` warning with `output: "standalone"` | `next start` runs cleanly for local dev; production container uses `node .next/standalone/server.js`. |
| INFO-04 | **INFORMATIONAL** | External providers abstracted | SMTP, HTTP SMS, Telegram Bot API, and payment gateway adapters are implemented as clean abstractions; dev adapters record locally without fabricating delivery or payment success. |
| INFO-05 | **INFORMATIONAL** | Clinic privacy posture | Only minimal contact/scheduling data is stored; no diagnoses, prescriptions, or EHR records are collected. No medical regulatory certification is claimed. |

---

## 5. Database Integrity & Concurrency Findings

- **Double-Booking Prevention:** 5 concurrent public booking requests for the exact same staff/slot returned **exactly 1 × `201`** and **4 × `409`**.
- **PostgreSQL Exclusion Constraint:** Direct ORM insert bypassing service logic raises `IntegrityError` via `excl_appointments_no_staff_overlap` (`btree_gist`).
- **Atomic Queue Ticket Numbering:** 6 concurrent threads creating 8 walk-in tickets produced **8 unique** daily ticket numbers (`INSERT ... ON CONFLICT DO UPDATE RETURNING`).
- **Concurrent `call-next` Protection:** 5 concurrent `POST /queues/{id}/call-next` requests on a single waiting ticket returned **exactly 1 × `200`** and **4 × `404`/`409`** (row-level `FOR UPDATE` locking).
- **Redis Resilience:** With Redis mocked unavailable (`get_redis() -> None`), queue ticket creation and public display reads continue functioning against PostgreSQL.
- **PostgreSQL RLS Verified:** Connected as `NOBYPASSRLS` role `queueflow_app`; queries return `0` rows without `app.current_org_id` and strictly tenant-scoped rows with `set_config('app.current_org_id', ..., true)`.
- **Backup Integrity:** `scripts/backup-postgres.sh` produced a valid compressed custom dump (`323` TOC entries including `btree_gist` and `pgcrypto`), verified with `sha256sum -c` and `pg_restore --list`.

---

## 6. WebSocket & Real-Time Findings

- Unauthenticated WebSocket connections to `/api/v1/ws/branch/{branch_id}` are rejected.
- Cross-tenant WebSocket subscriptions are rejected.
- Live Redis pub/sub delivers `QUEUE_TICKET_CREATED` simultaneously to both authenticated branch sockets and anonymous display sockets.
- Zero PII (`customer_name`, `customer_phone`) appears in WebSocket broadcast frames, public ticket REST responses, or public TV display snapshots.
- Verified automatic browser reconnection live when the FastAPI backend restarted (`WebSocket /api/v1/ws/display/... [accepted]`).

---

## 7. Performance Measurements (Localhost)

| Measurement | Latency |
|---|---:|
| Frontend `/` TTFB (Next.js production build) | `1.56 ms` |
| Backend `/api/v1/health` | `1.15–1.4 ms` |
| Backend `/api/v1/ready` (DB + Redis checks) | `2.02 ms` |
| Backend `/api/v1/public/businesses/addis-care-clinic` | `4.07 ms` |
| Backend `/api/v1/dashboard/overview` | `6.2–6.7 ms` |
| Backend `POST /api/v1/queue-tickets` (counter + estimator + Redis pub/sub) | `12.5–14.0 ms` |
| Backend `POST /api/v1/appointments` (row lock + conflict check + usage + audit) | `32.8–35.1 ms` |

No slow queries or timeouts were observed under moderate local concurrency. For larger production deployments, add connection pooling tuning (PgBouncer), Redis Sentinel/managed HA, and periodic archival of old `queue_events` / `audit_logs`.

---

## 8. Recommended Production-Readiness Actions Before Public Launch

1. **TLS & Reverse Proxy:** Enable `infrastructure/nginx/nginx.prod.conf` with real TLS certificates (`fullchain.pem`/`privkey.pem`) and set `COOKIE_SECURE=true`.
2. **Secrets:** Generate distinct, strong `SECRET_KEY`, `ENCRYPTION_KEY` (Fernet), and `POSTGRES_PASSWORD` values in `.env` (never commit `.env`).
3. **Database RLS Role:** Configure the production backend/worker `DATABASE_URL` to connect as the `NOBYPASSRLS` role `queueflow_app` with `GRANT SELECT, INSERT, UPDATE, DELETE` on migrated tables (run migrations with the owner/superuser role).
4. **External Providers:** Configure SMTP, SMS gateway HTTP endpoint, Telegram Bot token + webhook secret, and payment provider webhook verification as needed.
5. **Monitoring & Backups:** Schedule `scripts/backup-postgres.sh` with off-host encrypted storage and periodically test `scripts/restore-postgres.sh` against a staging DB.
6. **Commit QA Fixes:** Commit the audit fixes and regression tests in the working tree once reviewed.
