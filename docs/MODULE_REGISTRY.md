# Universal Module Registry

The Universal Module Registry allows one modular ERP platform to serve Retail, Restaurant, Education, Healthcare, Manufacturing, Construction, Hotel, Transportation, Agriculture, and IT Consultancy businesses without building separate applications or letting tenants execute arbitrary plugin code.

## Database Schema (Migration `0004_branding_and_modules`)

| Table | Purpose | RLS |
| --- | --- | --- |
| `module_registry` | Global declarative catalog (key, name, category, version, `is_core`, `is_active`, `min_plan_tier`, nav route/icon/group/sort, `configuration_schema`) | Read all; write `app_is_platform_admin()` only |
| `industries` | Extended Phase 3 catalog (reuses existing `industries` table; aliased as `industry_key`/`industry_name`) | Read all; write `app_is_platform_admin()` only |
| `industry_module_defaults` | Maps industries to default and required modules | Read all; write `app_is_platform_admin()` only |
| `module_dependencies` | Directed acyclic graph (`required` / `recommended` edges, self-dependency prevented by CHECK constraint) | Read all; write `app_is_platform_admin()` only |
| `tenant_industries` | Links tenants to one or more industries (`is_primary`) | `FORCE RLS` (`tenant_id = app_current_tenant_id() OR app_is_platform_admin()`) |
| `tenant_modules` | Per-tenant activation status (`active`/`inactive`), `activation_source`, actor, timestamps, safe JSONB `configuration` | `FORCE RLS` |
| `module_activation_history` | Append-only audit trail of every activation and deactivation transition | `FORCE RLS` |

## Declarative Safety

- **No executable code**: `module_registry` stores metadata only. Tenant `configuration` JSONB is validated by `validate_safe_configuration()` rejecting prototype-pollution keys (`__proto__`, `prototype`, `constructor`, `__class__`, `__globals__`), nesting > 4 levels, non-JSON primitives, and payloads > 16 KB.
- **No data loss**: Deactivating a module flips `tenant_modules.status = 'inactive'` and sets `deactivated_at`, preserving the row, its `configuration`, and any future operational tables.
- **Plan entitlements**: Every module specifies `min_plan_tier` (`free` < `starter` < `professional` < `enterprise` < `custom`), checked against `tenants.plan_tier`.
- **Dynamic navigation**: `GET /api/v1/modules/active` computes sorted navigation groups (`Core`, `Operations`, `CRM`, `Finance`, `Analytics`, `Workforce`, `System`, and industry groups). The Next.js `AppShell` renders navigation strictly from this response — there are no hardcoded per-industry sidebars.

## Scope Boundary

Phase 4 delivers registry metadata, DAG enforcement, automatic activation, dynamic navigation, and configuration storage. Operational internals (POS checkout, KOT, student grading, manufacturing BOM execution, etc.) belong to Phases 5–8.
