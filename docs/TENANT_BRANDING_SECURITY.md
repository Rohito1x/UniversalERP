# Tenant Branding & Module Security

Phase 4 preserves all Phase 2 and Phase 3 multi-tenant guarantees using defense in depth across API authorization, PostgreSQL RLS, private object storage, and Redis caching.

## Controls Implemented

1. **Zero Trust in Client Tenant IDs**:
   - Every branding and module endpoint resolves `tenant_id` exclusively from the authenticated server-side session (`require_active_tenant_id(auth)`) and verifies active membership + active tenant via `resolve_authorized_tenant()`.
   - Missing active workspace fails with `409 NO_ACTIVE_WORKSPACE`.
   - Cross-tenant logo reads are blocked both by RLS (`business_logos`) and by `assert_key_belongs_to_tenant()`.
2. **PostgreSQL Row-Level Security (`NOBYPASSRLS`)**:
   - `tenant_branding`, `tenant_industries`, `tenant_modules`, and `module_activation_history` enable `ENABLE + FORCE ROW LEVEL SECURITY` scoped by `tenant_id = app_current_tenant_id() OR app_is_platform_admin()`.
   - Missing transaction-local tenant context returns zero rows.
   - Global registry tables (`industries`, `module_registry`, `industry_module_defaults`, `module_dependencies`) allow `SELECT` for authenticated users but restrict `INSERT`/`UPDATE`/`DELETE` strictly to `app_is_platform_admin()`.
   - Verified in integration tests using the restricted `erp_app` role (`rolbypassrls = false`).
3. **Role-Based Access Control (RBAC)**:
   - Any active member (`owner`, `admin`, `manager`, `member`, `viewer`) may read workspace branding, logo, active modules, and navigation.
   - Mutations (`PUT /branding`, `POST /branding/regenerate`, `POST /branding/logo`, `POST /modules/{key}/activate`, `POST /modules/{key}/deactivate`, `PUT /modules/{key}/configuration`) require `membership_role IN ('owner', 'admin')`.
   - Global catalog writes (`/api/v1/admin/modules*`, `/api/v1/admin/industries*`) require `is_platform_admin = true` **and** `set_platform_admin_context()`.
4. **Input & File Safety**:
   - Hex colors strictly validated against `^#[0-9A-Fa-f]{6}$`.
   - Logo replacement reuses Phase 3 `validate_and_sanitize_logo()` (blocks SVG, magic-byte checks, malware scan hook, 16 MP decompression bomb cap, EXIF-strip re-encoding, randomized private storage key).
   - Module `configuration` JSONB forbids prototype-pollution keys, arbitrary object types, nesting > 4, and payloads > 16 KB.
5. **Redis Cache Isolation**:
   - Every tenant cache key is constructed exclusively via `build_tenant_key(tenant_id, ...)` producing `erp:{env}:t:{tenant_uuid}:...`.
   - Caller `membership_role` and `permissions` are **never** served stale from the shared tenant module cache — they are recomputed per request.
   - Versioned keys and explicit invalidation after commit prevent stale theme or module bleed.
6. **Frontend Isolation**:
   - `AuthProvider.switchTenant()` and `logout()` immediately invoke `queryClient.clear()`.
   - `BrandingProvider` removes every injected `--brand-*` / `--tenant-*` CSS variable from `document.documentElement.style` when `activeTenantId` clears or changes.
   - Logo previews stream via authenticated `fetch()` blobs (`AuthBlobImage`) with `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`.
7. **Audit Logging**:
   - Theme generation, manual color updates, regeneration, logo replacement/views, module activations/deactivations, configuration updates, and auto-initialization all emit `tenant_audit_events`.
