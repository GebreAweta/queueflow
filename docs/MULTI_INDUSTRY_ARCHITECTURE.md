# QueueFlow Multi-Industry Platform — Architecture & Migration Plan

## 1. Goals
Transform QueueFlow from a single-pattern appointment + queue app into a **configuration-driven, multi-tenant, multi-industry SaaS** supporting **26 built-in business types** plus **tenant-defined custom business types**, without duplicating code per industry and without breaking existing tenants, authentication, tenant isolation, PostgreSQL constraints, or data.

## 2. Core Design Principle: Configuration Over Code
- One reusable SaaS core (Auth, Tenancy, Branches, Services, Staff, Customers, Appointments, Queues, Resources, Reservations, Workflows, Notifications, Analytics, Public Pages, Billing, Audit Logs).
- A centralized **Business-Type Registry** (`backend/app/core/business_types.py`) defines presets for all 26 industries: modules, bilingual terminology (`en`/`am`), sidebar navigation, service categories, staff role labels (mapped strictly to approved RBAC permissions), resource types, workflow statuses, custom fields, theme defaults, public page blocks, and industry safety notices.
- Per-tenant overrides live in PostgreSQL (`business_configurations`, `business_modules`, `custom_terminology`, `custom_field_definitions`, `business_themes`, `business_page_configurations`, `service_workflows`, `workflow_statuses`, `resource_types`, `custom_roles`).

## 3. Non-Destructive Database Migration (`0002_multi_industry_platform`)
- Extends `organizations` with nullable `business_type_slug` (no columns dropped or renamed).
- Adds 14 new tables with UUID PKs, UTC timestamps, foreign keys, indexes, and fail-closed PostgreSQL Row-Level Security (`tenant_isolation_*`) on all tenant-owned tables.
- Adds PostgreSQL `btree_gist` exclusion constraint `excl_reservations_no_overlap` on `reservations` for exclusive resources (hotel rooms, tables, repair bays, single parking spots).
- Backfills existing organizations (e.g., `addis-care-clinic` → `medical_clinic`) with their configuration, modules, theme, page config, workflows, and resource types inside the migration/provisioning path.
- Fully reversible `downgrade()`.

## 4. Security Boundaries
- **Public Page Builder:** Stores validated JSON blocks with an explicit `ALLOWED_BLOCK_TYPES` allowlist and URL scheme validation (`http://`, `https://`, or `/`). **Zero executable HTML, JS, or `dangerouslySetInnerHTML`.**
- **Custom Roles:** Composed strictly from the approved `Permission` enum; cannot grant platform-admin rights or bypass tenant checks.
- **Business Type Switching:** Requires preview + explicit confirmation, logs an audit entry, and **never deletes existing records**.
- **Global Templates:** Only platform super admins can create/edit global built-in business types. Tenants may only create custom business types scoped to their own `organization_id`.
- **Industry Safety:** Hospitals display a non-triage disclaimer; clinics minimize collected fields (no EHR/diagnoses by default); banks disallow PIN/card credential fields.
