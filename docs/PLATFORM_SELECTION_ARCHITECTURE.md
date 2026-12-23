# Industry-Based Platform Selection & Strict Module Access Control

## Overview

The Universal ERP SaaS operates as a single modular monolith and PostgreSQL 17 database (`FORCE RLS`), presenting **20 specialized industry ERP experiences**:

`retail_erp`, `wholesale_erp`, `hotel_erp`, `school_erp`, `college_erp`, `university_erp`, `hospital_erp`, `clinic_erp`, `pharmacy_erp`, `restaurant_erp`, `cafe_erp`, `manufacturing_erp`, `construction_erp`, `real_estate_erp`, `transportation_erp`, `logistics_erp`, `agriculture_erp`, `it_company_erp`, `consultancy_erp`, and `general_business_erp`.

## Database Schema (Migration `0014_industry_platforms_rbac`)

| Table | Purpose | RLS Policy |
| --- | --- | --- |
| `industry_platforms` | Global platform catalog (metadata, icon, dashboard route, config JSONB) | Read-all / write platform-admin |
| `platform_modules` | Platform → `module_registry` allowlist (`is_enabled`, `is_shared`, `is_default`) | Read-all / write platform-admin |
| `tenant_platform_configurations` | Active primary platform binding per tenant (partial unique index enforces max 1 active primary) | Tenant OR platform-admin (`FORCE RLS`) |
| `user_platform_access` | Explicit user access grant per `(user_id, tenant_id, platform_id)` | Own user / tenant / platform-admin (`FORCE RLS`) |
| `platform_access_audit_logs` | Immutable audit trail for selections, switches, denials, and migrations | **Strictly append-only** (UPDATE/DELETE denied) |
| `platform_change_requests` | Controlled migration workflow with impact preview, confirmation, and review | Tenant OR platform-admin (`FORCE RLS`) |
| `user_sessions.active_platform_id` | Server-side session binding to the active platform | Existing session auth layer |

## Enforcement Architecture

Every protected request passes through the centralized **Industry Access Control Layer** (`app/platforms/service.py`):

1. `authorize_module_and_permission()` (`app/core/erp_deps.py`) calls `assert_module_allowed_for_platform()`.
2. `authorize_any_module()` (`app/industries/common.py`) calls `assert_platform_matches_any_module()`.
3. `activate_tenant_module()` (`app/modules/service.py`) rejects activating modules outside the tenant's primary platform (`403 PLATFORM_MODULE_FORBIDDEN`).
4. `list_tenant_modules()` & `get_active_modules_payload()` fail-closed to ONLY modules permitted for the active primary platform.
5. `PlatformGuard` (`frontend/src/components/layout/platform-guard.tsx`) blocks manual navigation to unrelated industry routes in the browser while the backend enforces `403`.

## Controlled Platform Migration Workflow

1. Owner/Admin previews impact via `GET /api/v1/tenant/platform-change-impact/{target_platform_id}`.
2. Owner/Admin submits `POST /api/v1/tenant/platform-change-request` with `owner_confirmed: true`.
3. Super Admin reviews via `POST /api/v1/admin/platform-change-requests/{id}/review`.
4. Approval archives the previous `tenant_platform_configurations` row, activates the new primary platform, migrates `user_platform_access`, marks incompatible `tenant_modules` as `inactive` (**zero business records deleted**), writes audit logs, and invalidates Redis caches.
