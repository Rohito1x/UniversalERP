# Business Onboarding Database Design — Phase 3

**Alembic Migration:** `0003_business_onboarding` (revises `0002_auth_and_multitenancy_rls`)

## Schema Additions

### Identity Extension
- `users.is_platform_admin` (`BOOLEAN NOT NULL DEFAULT false`) — gates platform verification routes and `app_is_platform_admin()` PostgreSQL verification.

### Global Reference Tables (`SELECT`-only for `erp_app`; `business_document_requirements` admin-managed)
- `countries` (seeded: `NP`, `IN`, `US`, `GB`)
- `provinces` (seeded: Nepal's 7 provinces `NP-P1`..`NP-P7`)
- `districts` (seeded: major districts linked to provinces)
- `municipalities` (seeded: major metropolitan / sub-metropolitan / municipal local levels)
- `industries` (seeded: 10 universal ERP industries with planned `default_modules` metadata)
- `business_document_requirements` (seeded: dynamic country/industry requirements)

### Tenant-Owned Tables (`ENABLE + FORCE ROW LEVEL SECURITY`)
All 8 tables enforce:
`tenant_id = app_current_tenant_id() OR app_is_platform_admin()` for `SELECT`, `INSERT`, `UPDATE`, and `DELETE`:
1. `business_profiles` (`UNIQUE (tenant_id)`, `UNIQUE (tenant_id, id)`)
2. `business_tax_profiles` (`UNIQUE (tenant_id)`)
3. `business_logos` (partial unique index ensuring ≤ 1 `is_active = true` per tenant; unique `storage_key`)
4. `business_documents` (status CHECK constraint, `replaces_document_id` history chain, unique `storage_key`)
5. `business_onboarding_applications` (`UNIQUE (tenant_id)`, step CHECK 1..7, status CHECK, `internal_notes` excluded from owner APIs)
6. `business_verification_history` (transition trail per application)
7. `business_settings` (`UNIQUE (tenant_id)`)
8. `outbox_events` (transactional outbox for reliable post-commit async notifications)

### Existing Policy Updates
`tenants`, `tenant_users`, and `tenant_audit_events` policies extend `SELECT`/`UPDATE` (and `INSERT` on `tenant_audit_events`) with `OR app_is_platform_admin()` so verified platform admins can review and activate tenants strictly without `BYPASSRLS`.
