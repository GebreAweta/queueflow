# QueueFlow Platform Super Admin Architecture

## 1. Two-Scope Authorization Boundary
- **Platform Administration (`/api/v1/platform/*`, `/platform/*`):** Managed exclusively via explicit `platform_roles`, `platform_permissions`, `platform_role_permissions`, and `platform_user_roles`. Deny-by-default on every endpoint. Never derived from email addresses, frontend state, URL params, or unverified claims.
- **Business Administration (`/api/v1/*`, `/dashboard/*`):** Strictly tenant-scoped via `organization_members` + PostgreSQL Row-Level Security (`app.current_org_id`). Business owners/admins cannot access `/api/v1/platform/*` or grant platform roles.

## 2. Platform Roles & Granular Permissions
Roles: `PLATFORM_SUPER_ADMIN`, `PLATFORM_ADMIN`, `PLATFORM_SUPPORT_ADMIN`, `PLATFORM_BILLING_ADMIN`, `PLATFORM_OPERATIONS_ADMIN`, `PLATFORM_AUDITOR`.
Permissions: `platform.dashboard.read`, `platform.businesses.read`, `platform.businesses.update`, `platform.businesses.suspend`, `platform.users.read`, `platform.users.suspend`, `platform.business_types.manage`, `platform.modules.manage`, `platform.subscriptions.manage`, `platform.analytics.read`, `platform.audit_logs.read`, `platform.settings.manage`, `platform.admins.manage`, `platform.support_access.manage`, `platform.health.read`.

## 3. Safeguards
- **Final Super Admin Protection:** Removing/disabling the last active `PLATFORM_SUPER_ADMIN` fails with `409 LAST_SUPER_ADMIN`.
- **No Self-Escalation:** Non-Super-Admins cannot assign `PLATFORM_SUPER_ADMIN` or escalate their own privileges.
- **Immediate Session Revocation:** `users.token_version` is embedded in JWTs (`tv`) and verified on every request; revoking sessions atomically bumps `token_version` and revokes all refresh tokens.
- **Controlled Support Access:** Explicit permission, required reason, time-limited TTL (max 4 hours), visible banner, full audit trail, explicit termination, and restricted destructive actions.
- **Safe Bootstrap:** `python -m app.cli create-platform-admin` reads password via `getpass` or `PLATFORM_ADMIN_PASSWORD` env var (never plaintext CLI args), requires >= 12 characters, refuses duplicate default bootstrap, and writes a `platform_audit_logs` record.
