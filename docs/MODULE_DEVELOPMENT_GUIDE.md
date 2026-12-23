# Module Development Guide

> **Implementation Phase:** Phase 4 (Module Engine) & Phase 7 (Industry Modules) — Design Baseline.

Each ERP module (core or industry-specific) must define a declarative manifest containing:
- `slug` (unique ID, e.g., `pos`, `restaurant_kot`, `school_fees`)
- `name`, `description`, `version` (SemVer)
- `category` (`core` | `industry`)
- `industry_compatibility` (list of industry slugs or `*`)
- `dependencies` (DAG edges; e.g., `pos` → `["sales", "inventory"]`, `payroll` → `["hr", "accounting"]`, `restaurant_kot` → `["restaurant_orders"]`, `manufacturing` → `["inventory"]`, `school_fees` → `["student_records"]`)
- `permissions` (granular codes registered into `permissions` table)
- `navigation` metadata (frontend route/icon/group descriptor)
- `subscription_tier` / feature flag defaults

## Rules
1. Cycle detection runs before adding any `module_dependencies` edge.
2. Activating a module validates all transitive dependencies are active (or atomically prompts/activates required compatible dependencies inside one transaction).
3. Deactivating a module **never drops tables or destroys historical tenant data**.
4. Industry modules live under `backend/app/industry_modules/<slug>/` with dedicated prefixed tables, models, Alembic migrations, routers, services, permissions, reports, and tests.
