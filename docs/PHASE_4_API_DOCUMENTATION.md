# Phase 4 API Documentation

All endpoints are versioned under `/api/v1/`. Protected workspace routes require `Authorization: Bearer <access_token>` with an active workspace selected via `POST /api/v1/tenants/switch`.

## Dynamic Branding (`/api/v1/branding`)

| Method | Path | Auth / Role | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/branding` | Active tenant member | Returns colors, `light_theme`, `dark_theme`, `extracted_palette`, `css_variables_light`, `css_variables_dark`, `theme_mode`, `theme_source`, `version`, `logo_url`. Redis-cached per tenant/version. |
| `PUT` | `/api/v1/branding` | Owner / Admin | Updates optional `primary_color`, `secondary_color`, `accent_color` (`#RRGGBB`), and/or `theme_mode` (`light`/`dark`/`system`). Sets `theme_source = "manual"` when colors change, bumps `version`, invalidates cache. |
| `POST` | `/api/v1/branding/regenerate` | Owner / Admin | Re-extracts palette from the active private logo (or enterprise fallback if monochrome/missing) and resets `theme_source` to `auto`/`default`. |
| `POST` | `/api/v1/branding/preview` | Authenticated | Stateless palette preview returning WCAG-checked `light_theme`, `dark_theme`, and CSS variable maps without mutating DB or cache. |
| `GET` | `/api/v1/branding/logo` | Active tenant member | Streams private active workspace logo bytes (`private, no-store`, `nosniff`, audited). |
| `POST` | `/api/v1/branding/logo` | Owner / Admin | Multipart upload (`file`, optional `crop_*`) replacing active workspace logo safely, re-extracting palette (preserves manual overrides while updating `logo_id` & `extracted_palette`), invalidating cache. |

## Universal Modules (`/api/v1/modules`)

| Method | Path | Auth / Role | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/modules` | Active tenant member | Full catalog annotated with `tenant_status`, `is_recommended_for_industry`, `is_plan_eligible`, `dependencies`, and `dependents`. |
| `GET` | `/api/v1/modules/available` | Active tenant member | Subset of modules currently inactive for the workspace. |
| `GET` | `/api/v1/modules/active` | Active tenant member | Flutter + Web payload: `tenant_id`, `plan_tier`, `membership_role`, `permissions`, `industries`, active `modules`, sorted `navigation`, and `version`. |
| `POST` | `/api/v1/modules/{module_key}/activate` | Owner / Admin | Idempotent DAG activation. Auto-activates eligible required deps (`auto_dependency`). Returns `403 PLAN_UPGRADE_REQUIRED` if target or any inactive required dep exceeds `tenants.plan_tier`. |
| `POST` | `/api/v1/modules/{module_key}/deactivate` | Owner / Admin | Safely deactivates non-core module if no active module requires it (`409 CORE_MODULE_LOCKED`, `409 MODULE_HAS_ACTIVE_DEPENDENTS`). Preserves row & JSONB config. |
| `GET` | `/api/v1/modules/{module_key}/configuration` | Active tenant member | Returns stored non-executable configuration JSONB and `configuration_schema`. |
| `PUT` | `/api/v1/modules/{module_key}/configuration` | Owner / Admin | Validates & saves configuration JSONB for an active module. |

## Industry Registry (`/api/v1/industries`)

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/industries` | Authenticated | Lists active industries and `default_module_keys` (system-cached 120s). |
| `GET` | `/api/v1/industries/{industry_key}` | Authenticated | Industry details with full default module catalog objects. |
| `GET` | `/api/v1/industries/{industry_key}/modules` | Authenticated | Default module catalog objects mapped to the industry. |

## Super Admin Registry (`/api/v1/admin`)

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/admin/modules` | Platform Admin | Lists all global modules with dependencies and `active_tenant_count`. |
| `POST` | `/api/v1/admin/modules` | Platform Admin | Creates a global module and optional dependencies (rejects cycles with `400 DEPENDENCY_CYCLE_DETECTED`). |
| `PUT` | `/api/v1/admin/modules/{module_id}` | Platform Admin | Updates metadata, `min_plan_tier`, `is_active`, or dependencies (cycle-checked). |
| `GET` | `/api/v1/admin/industries` | Platform Admin | Lists all industries including inactive ones. |
| `POST` | `/api/v1/admin/industries` | Platform Admin | Creates an industry and syncs `default_module_keys`. |
| `PUT` | `/api/v1/admin/industries/{industry_id}` | Platform Admin | Updates industry metadata or `default_module_keys`. |

## Key Error Codes

- `409 NO_ACTIVE_WORKSPACE` — Call `POST /api/v1/tenants/switch` first.
- `403 BRANDING_ADMIN_REQUIRED` / `403 MODULE_ADMIN_REQUIRED` — Caller is not workspace owner/admin.
- `403 PLAN_UPGRADE_REQUIRED` — Requested module or required dependency exceeds `tenants.plan_tier`.
- `409 CORE_MODULE_LOCKED` — Core module cannot be deactivated.
- `409 MODULE_HAS_ACTIVE_DEPENDENTS` — Active dependent module(s) must be deactivated first.
- `400 DEPENDENCY_CYCLE_DETECTED` — Admin dependency edit would create a cycle.
- `400 INVALID_MODULE_CONFIG` — Forbidden key, excessive nesting, or oversized JSONB payload.
