# Changelog

All notable changes to the Universal ERP SaaS Platform are documented in this file.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and Semantic Versioning.

## [0.5.0] - 2026-12-22

### Phase 5 — Core ERP Modules & Business Operations
- Added `reportlab` and `openpyxl` backend dependencies; added `recharts` frontend dependency.
- Added Alembic migration `0005_core_erp_operations` creating 36 normalized tenant-owned tables (`units_of_measure`, `product_categories`, `product_brands`, `products`, `product_variants`, `product_images`, `warehouses`, `warehouse_locations`, `inventory_balances`, `inventory_movements`, `inventory_cost_layers`, `inventory_reservations`, `stock_transfers`, `stock_transfer_items`, `customers`, `customer_addresses`, `suppliers`, `party_payments`, `quotations`, `quotation_items`, `orders`, `order_items`, `sales_documents`, `sales_document_items`, `sales_returns`, `sales_return_items`, `purchase_documents`, `purchase_document_items`, `goods_receipts`, `goods_receipt_items`, `purchase_returns`, `purchase_return_items`, `expense_categories`, `expenses`, `business_document_sequences`, `business_document_snapshots`) with `ENABLE + FORCE ROW LEVEL SECURITY`, append-only RLS denial of UPDATE/DELETE on `inventory_movements` and `business_document_snapshots`, `erp_app` DML grants, and updated `module_registry.route_path` entries.
- Implemented shared decimal-safe money/tax math (`app/core/money.py`), atomic sequential document numbering (`app/core/sequences.py`), Phase 4 module-activation + RBAC gating (`app/core/erp_deps.py`), and pure-Python XML-escaped branded A4 PDF engine (`app/core/pdf_engine.py`).
- Implemented products/services/variants + CSV/XLSX import/export, immutable inventory ledger (`SELECT ... FOR UPDATE`, WAC & FIFO cost layers, negative-stock prevention), warehouse transfers (source-only dispatch → destination-only receipt), CRM customers/suppliers with duplicate warnings & credit limits, sales/quotations/orders/returns/cancellations, purchases with PO-no-stock-gain + GRN partial receipts + returns, basic expenses with receipt uploads, and real-time PostgreSQL dashboard analytics.
- Built branded Next.js pages: `/dashboard` (Recharts live analytics), `/products`, `/inventory`, `/customers`, `/suppliers`, `/sales`, `/purchases`, `/expenses`.
- Added unit tests (`test_money_and_costing.py`) and Testcontainers PG17 `NOBYPASSRLS` + Redis 7 integration tests (`test_phase5_core_erp.py` including 5-thread concurrent oversell proof, FIFO costing, snapshot immutability, partial GRN, append-only RLS, and `0005` downgrade/upgrade).
- Added 12 Phase 5 documentation files under `docs/`.

## [0.4.0] - 2026-12-22

### Phase 4 — Dynamic Branding Engine & Universal Module Activation
- Extended `tenants` (`plan_tier` with CHECK constraint) and reused Phase 3 `industries` (added timestamps).
- Added Alembic migration `0004_branding_and_modules` creating 7 tables (`module_registry`, `industry_module_defaults`, `module_dependencies`, `tenant_branding`, `tenant_industries`, `tenant_modules`, `module_activation_history`), seeding 78 core + 10-industry modules, 49 DAG dependency edges, and 10 industry default mappings with `ENABLE + FORCE ROW LEVEL SECURITY` and `erp_app` DML grants.
- Implemented Pillow safe dominant-color extraction & WCAG 2.1 accessible light/dark palette engine (`app/business/color_engine.py`) with monochrome/transparent fallback, manual hex overrides, preview, regenerate, workspace logo replacement, and versioned tenant-scoped Redis cache (`app/business/branding_service.py`).
- Implemented universal module registry, 3-color DFS cycle detection, transitive DAG dependency activation, plan-tier entitlement gating, safe deactivation blocking active dependents, JSONB safety validation, and Super Admin registry CRUD (`app/modules/service.py`, `app/modules/admin_service.py`).
- Hooked automatic logo color extraction into `upload_business_logo()` and atomic module/branding initialization into `approve_and_activate_application()`.
- Exposed `/api/v1/branding*`, `/api/v1/modules*`, `/api/v1/industries*`, and `/api/v1/admin/{modules,industries}*` REST routes (Web + Flutter compatible).
- Built dynamic Next.js `BrandingProvider`, workspace switcher & registry-driven `AppShell` sidebar, `/dashboard`, `/settings/branding`, `/settings/modules`, `/admin/modules`, and `/modules/[moduleKey]`.
- Added unit tests (`test_color_engine.py`, `test_module_dag.py`) and Testcontainers PostgreSQL 17 `NOBYPASSRLS` + Redis 7 integration tests (`test_phase4_branding_and_modules.py`).
- Added `DYNAMIC_BRANDING_ENGINE.md`, `MODULE_REGISTRY.md`, `INDUSTRY_CONFIGURATION.md`, `MODULE_DEPENDENCIES.md`, `TENANT_BRANDING_SECURITY.md`, and `PHASE_4_API_DOCUMENTATION.md`.

## [0.3.0] - 2026-12-22

### Phase 3 — Business Registration & Onboarding System
- Added `pillow`, `boto3`, and `python-multipart` dependencies.
- Added Alembic migration `0003_business_onboarding`: `users.is_platform_admin`, verified `app_is_platform_admin()` SECURITY DEFINER check, reference tables (`countries`, `provinces`, `districts`, `municipalities`, `industries`, `business_document_requirements`) seeded for Nepal + international baseline, and 8 RLS-protected tenant-owned tables (`business_profiles`, `business_tax_profiles`, `business_logos`, `business_documents`, `business_onboarding_applications`, `business_verification_history`, `business_settings`, `outbox_events`).
- Implemented private S3-compatible object storage adapter (`app/business/storage.py`), strict logo/document validation + Pillow re-encoding + cropping + malware scanning hook (`app/business/file_security.py`), country compliance adapters (`app/taxation/adapters.py`), onboarding workflow (`app/business/service.py`), admin verification & idempotent atomic activation (`app/business/verification_service.py`), and Celery outbox dispatcher (`app/workers/tasks/onboarding.py`).
- Exposed `/api/v1/onboarding/*` and `/api/v1/admin/onboarding/*` REST routes.
- Built Next.js `/auth`, 7-step `/onboarding` wizard, `/onboarding/status` dashboard, and `/admin/onboarding` verification console using React Hook Form, Zod, TanStack Query, and authenticated private blob previews.
- Added Phase 3 unit (`28/28` total passed) and Testcontainers PostgreSQL 17 `NOBYPASSRLS` integration tests (`5/5` total passed).
- Added/updated `BUSINESS_ONBOARDING.md`, `BUSINESS_VERIFICATION.md`, `DOCUMENT_MANAGEMENT.md`, `LOGO_UPLOAD_SECURITY.md`, `BUSINESS_DATABASE_DESIGN.md`, `API_SPECIFICATION.md`, `DEVELOPMENT_ROADMAP.md`, `README.md`, and `PROJECT_STATUS.md`.

## [0.2.0] - 2026-12-22

### Phase 2 — Authentication & Multi-Tenant Security
- Added `argon2-cffi`, `pyjwt`, `cryptography`, `pyotp`, and `email-validator` dependencies.
- Added Alembic migration `0002_auth_and_multitenancy_rls` creating `users`, `user_devices`, `user_sessions`, `refresh_tokens`, `email_verifications`, `password_reset_tokens`, `login_history`, `user_mfa`, `tenants`, `tenant_users`, `tenant_audit_events`, and fail-closed `app_current_tenant_id()` / `app_current_user_id()` functions with `ENABLE + FORCE ROW LEVEL SECURITY` on `tenants`, `tenant_users`, and `tenant_audit_events`.
- Implemented Argon2id hashing + dummy timing check, short-lived JWT access tokens, rotating hashed refresh tokens with family reuse detection, `HttpOnly` cookie + `Origin` CSRF validation, Redis IP rate limiting & account lockout, enumeration-safe password reset, email verification, encrypted TOTP MFA foundation, session/device/login-history management, and account suspension/recovery services.
- Implemented multi-tenant workspace resolution, switching, membership RBAC (owner/admin/manager/member/viewer), self-escalation & last-owner protections, tenant-scoped audit recording, and Celery `tenant_task_session()` context manager.
- Exposed `/api/v1/auth/*`, `/api/v1/users/me*`, `/api/v1/tenants*`, and `/api/v1/tenants/{tenant_id}/members*` REST endpoints.
- Added comprehensive unit (`23` passed) and Testcontainers PostgreSQL 17 + Redis 7 restricted-role RLS integration security tests (`4` passed).
- Added `docs/AUTHENTICATION.md` and `docs/DATABASE_SECURITY.md`; updated `TENANT_ISOLATION.md`, `API_SPECIFICATION.md`, `SECURITY_ARCHITECTURE.md`, `README.md`, and `PROJECT_STATUS.md`.

## [0.1.0] - 2026-12-22

### Phase 0 — Discovery & Architecture
- Added full Phase 0 architectural documentation suite under `docs/`:
  - `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `ERD.md`, `API_SPECIFICATION.md`,
    `SECURITY_ARCHITECTURE.md`, `TENANT_ISOLATION.md`, `DEVELOPMENT_ROADMAP.md`,
    `TESTING_STRATEGY.md`, plus baseline domain guides (`MODULE_DEVELOPMENT_GUIDE.md`,
    `BUSINESS_ONBOARDING.md`, `INVOICE_ENGINE.md`, `ACCOUNTING_RULES.md`,
    `NEPAL_TAX_INTEGRATION.md`, `PAYMENT_INTEGRATION.md`, `DEPLOYMENT_GUIDE.md`,
    `BACKUP_RECOVERY.md`).
- Added Architecture Decision Records (`docs/adr/0001` through `0005`).

### Phase 1 — Infrastructure & Project Foundation
- Initialized monorepo layout (`backend/`, `frontend/`, `mobile/`, `infrastructure/`, `docs/`, `scripts/`, `.github/workflows/`).
- Configured FastAPI modular monolith skeleton with all 27 domain packages and `/api/v1/` versioning.
- Configured SQLAlchemy 2.x + Psycopg 3 synchronous transactional engine and least-privilege `erp_app` runtime DB role initialization script (`infrastructure/docker/postgres/init.sql`).
- Configured Alembic migration environment and baseline migration `0001_initial_foundation` (`system_metadata` table and extensions check).
- Configured Redis client helper with tenant-aware key namespacing and Celery worker configuration with JSON-only serialization and health ping task.
- Added structured JSON logging with secret redaction, request correlation ID middleware, security headers middleware, and standardized error responses.
- Implemented real health and metadata endpoints (`/api/v1/health/live`, `/api/v1/health/ready`, `/api/v1/health/worker`, `/api/v1/meta`).
- Scaffolded Next.js (App Router) + React + TypeScript + Tailwind CSS frontend shell with CSS tenant branding tokens, light/dark mode, responsive layout, TanStack Query live backend telemetry panel, and honest Phase 0–13 roadmap status.
- Added Docker Compose stack (PostgreSQL 17, Redis 7, MinIO, migrate, backend, celery-worker, frontend), Nginx reverse proxy template, Prometheus baseline config, GitHub Actions CI workflow, and Pytest unit + Testcontainers integration tests.
