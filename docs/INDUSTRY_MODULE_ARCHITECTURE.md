# Industry Module Architecture (Phase 7)

All 10 industry modules are built as independent packages inside `backend/app/industries/` within the existing FastAPI modular monolith (no microservices per industry).

## Shared Foundations Reused
- Phase 2/3: Authentication, multi-tenant context, `ENABLE + FORCE ROW LEVEL SECURITY`, `tenants`, `users`.
- Phase 4: `module_registry`, `tenant_modules` activation checks (`authorize_any_module()`), dynamic branding CSS variables, dynamic `AppShell` sidebar routes.
- Phase 5: `products`, `warehouses`, `customers`, `suppliers`, `record_stock_movement`, `SalesDocument`, atomic `next_document_number`.
- Phase 6: `create_journal_internal()`, `post_sale_journal()`, `post_simple_gl()` — strict `Decimal` + balanced double-entry accounting.

## Tenant Workflow Configuration
`industry_configurations` (`backend/app/industries/config.py`) stores tenant-specific JSON workflow flags with sensible defaults per industry (no hardcoded frontend toggles).
