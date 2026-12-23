# Universal ERP SaaS Platform

Multi-industry, multi-tenant, AI-ready enterprise ERP SaaS platform — **Nepal first**, architected for global expansion.

> **Current Status:** Phases 0–5 (Architecture, Infrastructure, Auth & Multi-Tenancy, Onboarding & Verification, Dynamic Branding & Module Engine, and Core ERP Modules & Business Operations) are implemented. Double-entry accounting/GL posting, individual industry module workflows, SaaS billing expansion, Nepal payment/tax integrations, and the Android app remain scheduled from Phase 6 onward. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for exact verification results and pending scope.

## Core Architecture

- **Architectural Style:** Modular monolith (27 isolated backend domains ready for future selective extraction).
- **Backend:** Python 3.13+ · FastAPI (`/api/v1/`) · SQLAlchemy 2.x · Psycopg 3 · Pydantic v2 · Alembic · Celery · Redis · structlog JSON logging.
- **Database:** PostgreSQL 17 with UUID primary keys, composite tenant-aware foreign keys, and transaction-local Row-Level Security (RLS) enforced via a non-superuser `erp_app` runtime role.
- **Frontend:** Next.js (App Router) · React · TypeScript · Tailwind CSS · TanStack Query · React Hook Form · Zod.
- **Mobile (Phase 11):** Flutter / Dart Android application consuming the same `/api/v1/` API.
- **Storage & Infrastructure:** S3-compatible object storage (MinIO in local development), Docker Compose, Nginx, GitHub Actions CI, Prometheus/Grafana/Sentry hooks (production rollout in Phase 13).

## Monorepo Layout

```text
.
├── backend/              # FastAPI modular monolith, SQLAlchemy 2.x, Alembic, Celery, Pytest
├── frontend/             # Next.js + TypeScript + Tailwind CSS web ERP
├── mobile/               # Flutter Android app placeholder (Phase 11)
├── infrastructure/       # Postgres init, Nginx template, Prometheus baseline, deployment notes
├── docs/                 # Architecture, ERD, API, security, tenant isolation, roadmap, ADRs
├── scripts/              # Developer utility scripts
├── .github/workflows/    # CI pipeline
├── docker-compose.yml    # Local stack (PostgreSQL, Redis, MinIO, Backend, Celery, Frontend)
├── .env.example          # Environment variable template (never commit real secrets)
├── PROJECT_STATUS.md     # Phase completion tracker
└── CHANGELOG.md          # Release and phase history
```

## Quick Start (Docker Compose)

1. Copy the environment template and replace placeholder secrets for local use:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Start the full local stack:
   ```powershell
   docker compose up --build -d
   ```
3. Run database migrations (executed automatically by the `migrate` one-shot service, or manually):
   ```powershell
   docker compose exec backend alembic upgrade head
   ```
4. Verify live endpoints:
   - Frontend Shell: http://localhost:3000
   - Backend OpenAPI Docs: http://localhost:8000/api/docs
   - Liveness Probe: http://localhost:8000/api/v1/health/live
   - Readiness Probe: http://localhost:8000/api/v1/health/ready
   - Platform Metadata: http://localhost:8000/api/v1/meta
   - MinIO Console: http://localhost:9001

## Local Development Without Docker for App Processes

Run dependencies via Docker (`docker compose up -d postgres redis minio`), then run backend tests/dev server with `uv`:

```powershell
cd backend
uv sync --all-extras
uv run alembic upgrade head
uv run pytest
uv run uvicorn app.main:app --reload --port 8000
```

Frontend:

```powershell
cd frontend
npm ci
npm run dev
```

## Documentation Index

| Document | Purpose |
| --- | --- |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | System context, modular monolith boundaries, domain map, async/sync policy |
| [DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md) | Normalized PostgreSQL schema design, monetary rules, RLS, indexing |
| [ERD.md](docs/ERD.md) | Mermaid Entity-Relationship diagrams across core ERP domains |
| [API_SPECIFICATION.md](docs/API_SPECIFICATION.md) | `/api/v1/` conventions, error envelope, pagination, full endpoint plan |
| [SECURITY_ARCHITECTURE.md](docs/SECURITY_ARCHITECTURE.md) | STRIDE threat model, OWASP ASVS controls, auth/crypto/role separation |
| [TENANT_ISOLATION.md](docs/TENANT_ISOLATION.md) | Multi-tenant boundary enforcement (DB, Redis, Celery, S3, Exports) |
| [AUTHENTICATION.md](docs/AUTHENTICATION.md) | Argon2id, JWT/refresh rotation, reuse detection, CSRF, MFA, lockout |
| [DATABASE_SECURITY.md](docs/DATABASE_SECURITY.md) | PostgreSQL role separation, fail-closed GUCs, RLS policy matrix |
| [DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md) | Phased delivery plan (Phases 0–13) and acceptance gates |
| [TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md) | Unit, Testcontainers integration, RLS, concurrency, security, E2E strategy |
| [MODULE_DEVELOPMENT_GUIDE.md](docs/MODULE_DEVELOPMENT_GUIDE.md) | Module manifest, dependency resolver, extension rules |
| [BUSINESS_ONBOARDING.md](docs/BUSINESS_ONBOARDING.md) | 7-step onboarding, mandatory logo, dynamic legal documents, activation |
| [BUSINESS_VERIFICATION.md](docs/BUSINESS_VERIFICATION.md) | Admin verification state machine, segregation of duties, atomic activation |
| [DOCUMENT_MANAGEMENT.md](docs/DOCUMENT_MANAGEMENT.md) | Dynamic requirement engine, PDF/image validation, versioning history |
| [LOGO_UPLOAD_SECURITY.md](docs/LOGO_UPLOAD_SECURITY.md) | PNG/JPEG magic bytes, bomb cap, crop, EXIF strip, malware scan, private S3 |
| [BUSINESS_DATABASE_DESIGN.md](docs/BUSINESS_DATABASE_DESIGN.md) | Phase 3 reference catalog & 8 RLS-protected onboarding tables |
| [DYNAMIC_BRANDING_ENGINE.md](docs/DYNAMIC_BRANDING_ENGINE.md) | Pillow logo color extraction, WCAG palettes, CSS variables & Redis cache |
| [MODULE_REGISTRY.md](docs/MODULE_REGISTRY.md) | Universal module catalog, declarative safety & dynamic navigation |
| [INDUSTRY_CONFIGURATION.md](docs/INDUSTRY_CONFIGURATION.md) | 10-industry default module mappings & multi-industry onboarding |
| [MODULE_DEPENDENCIES.md](docs/MODULE_DEPENDENCIES.md) | DAG cycle detection, transitive activation & safe deactivation rules |
| [TENANT_BRANDING_SECURITY.md](docs/TENANT_BRANDING_SECURITY.md) | Phase 4 RLS, RBAC, cache, storage & frontend isolation controls |
| [PHASE_4_API_DOCUMENTATION.md](docs/PHASE_4_API_DOCUMENTATION.md) | Branding, module, industry & Super Admin registry REST endpoints |
| [CORE_ERP_ARCHITECTURE.md](docs/CORE_ERP_ARCHITECTURE.md) | Phase 5 shared operational domain map & core primitives |
| [PRODUCT_MANAGEMENT.md](docs/PRODUCT_MANAGEMENT.md) | Products, services, variants, costing & CSV/XLSX import/export |
| [INVENTORY_MANAGEMENT.md](docs/INVENTORY_MANAGEMENT.md) | Immutable movement ledger, row locks, WAC & FIFO costing layers |
| [WAREHOUSE_MANAGEMENT.md](docs/WAREHOUSE_MANAGEMENT.md) | Warehouses, locations & transit-safe transfer workflow |
| [CUSTOMER_MANAGEMENT.md](docs/CUSTOMER_MANAGEMENT.md) | Customers, duplicate warnings, credit limits & balances |
| [SUPPLIER_MANAGEMENT.md](docs/SUPPLIER_MANAGEMENT.md) | Supplier directory & live payable balances |
| [SALES_MANAGEMENT.md](docs/SALES_MANAGEMENT.md) | Sales documents, snapshots, cancellations, returns & payments |
| [PURCHASE_MANAGEMENT.md](docs/PURCHASE_MANAGEMENT.md) | POs, GRN partial receiving, returns & supplier payments |
| [QUOTATION_ORDER_MANAGEMENT.md](docs/QUOTATION_ORDER_MANAGEMENT.md) | Quotations, idempotent order conversion & order tracking |
| [EXPENSE_MANAGEMENT.md](docs/EXPENSE_MANAGEMENT.md) | Operational expenses, approvals & receipt uploads |
| [DOCUMENT_GENERATION.md](docs/DOCUMENT_GENERATION.md) | Branded ReportLab A4 PDF engine & immutable snapshots |
| [PHASE_5_API_DOCUMENTATION.md](docs/PHASE_5_API_DOCUMENTATION.md) | Phase 5 module-gated REST endpoint specification |
| [INVOICE_ENGINE.md](docs/INVOICE_ENGINE.md) | Numbering, snapshots, templates (A4/A5/thermal), credit/debit notes |
| [ACCOUNTING_RULES.md](docs/ACCOUNTING_RULES.md) | Double-entry invariants, posting, reversals, period locking |
| [NEPAL_TAX_INTEGRATION.md](docs/NEPAL_TAX_INTEGRATION.md) | Country compliance adapter, PAN/VAT, fiscal years, IRD/CBMS readiness |
| [PAYMENT_INTEGRATION.md](docs/PAYMENT_INTEGRATION.md) | Gateway adapter architecture (eSewa, Khalti, Fonepay, global) |
| [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md) | Deployment topology baseline and production checklist (Phase 13) |
| [BACKUP_RECOVERY.md](docs/BACKUP_RECOVERY.md) | Backup, PITR, encryption, and restore verification procedures |
| [ADRs](docs/adr/) | Architecture Decision Records (`0001`–`0005`) |
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | Current phase progress, test results, known issues |
