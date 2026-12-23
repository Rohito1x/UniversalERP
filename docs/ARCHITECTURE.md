# System Architecture — Universal ERP SaaS Platform

**Document Status:** Phase 0 Baseline (Approved for Phase 1 Foundation)  
**Target Market:** Nepal First (`NP`, `NPR`), designed for multi-country expansion  
**Architectural Style:** Modular Monolith (single deployable backend, strictly isolated domain modules)

---

## 1. High-Level System Context

```mermaid
flowchart TB
    subgraph Clients["Client Applications"]
        Web["Web ERP & Super Admin\n(Next.js / React / TS)"]
        Android["Android App\n(Flutter / Dart - Phase 11)"]
    end

    subgraph Edge["Edge & Ingress"]
        Nginx["Nginx Reverse Proxy\nTLS / Rate Limit / Headers"]
    end

    subgraph Backend["FastAPI Modular Monolith (/api/v1/)"]
        MW["Middleware: Request ID, Security Headers,\nStructured Logging, CORS, Rate Limit"]
        API["REST API Layer (OpenAPI / Pydantic v2)"]
        Domains["Domain Services\n(27 Isolated Modules)"]
        Adapters["Country & External Adapters\n(Nepal Compliance, Payments, Storage, Comms)"]
    end

    subgraph Async["Background Processing"]
        Celery["Celery Workers & Beat\n(JSON only, Tenant-Scoped)"]
    end

    subgraph Data["Data & State Layer"]
        PG["PostgreSQL 17\n(RLS + Composite FKs + ACID)"]
        Redis["Redis 7\n(Cache / Broker / Rate Limit)"]
        S3["S3-Compatible Object Storage\n(Logos, Legal Docs, PDFs, Exports)"]
    end

    subgraph Obs["Observability (Phase 13)"]
        Prom["Prometheus + Grafana"]
        Sentry["Sentry Error Tracking"]
    end

    Web --> Nginx
    Android --> Nginx
    Nginx --> MW --> API --> Domains
    Domains --> Adapters
    Domains --> PG
    Domains --> Redis
    Domains --> S3
    Domains -->|"Enqueue Tenant-Tagged Task"| Redis
    Redis --> Celery
    Celery --> PG
    Celery --> S3
    Adapters -->|"Payment Gateways / IRD Adapter"| Ext["External Providers"]
    Backend -.-> Prom
    Backend -.-> Sentry
    Celery -.-> Prom
```

## 2. Why Modular Monolith First

We intentionally avoid premature microservices (see [ADR-0001](adr/0001-modular-monolith.md)):

- **Transactional integrity:** Sales → Inventory movement → Invoice numbering → Double-entry journal posting must commit or roll back atomically inside one PostgreSQL transaction.
- **Tenant isolation:** One enforced RLS boundary (`app.current_tenant_id`) covers every core module without distributed authorization drift.
- **Operational velocity:** Single CI/CD artifact, unified Alembic migration graph, lower infrastructure cost for early Nepal market rollout.
- **Extraction readiness:** Each domain package exposes a narrow service interface and avoids cross-domain ORM writes, making later extraction (e.g., notification dispatcher, PDF renderer, IRD sync worker, or heavy analytics) straightforward.

## 3. Backend Domain Boundaries

Every package under `backend/app/` maps to one cohesive domain:

| Layer | Package | Responsibility | Phase |
| --- | --- | --- | --- |
| Foundation | `core` | Config, structured logging, secret redaction, exceptions, error envelopes, middleware | 1 |
| Foundation | `database` | SQLAlchemy 2.x engine/session, `Base`, tenant context helper, Redis client/namespacing | 1 |
| Foundation | `workers` | Celery app, JSON serialization config, beat schedule, health & async task runners | 1 |
| Foundation | `api` | API versioning (`/api/v1/`), router aggregation, dependencies, health & meta endpoints | 1 |
| Identity | `auth` | Registration, Argon2id, JWT/refresh rotation, MFA, sessions, devices, lockout | 2 |
| Identity | `tenants` | Tenant lifecycle, `tenant_users` membership, workspace switching, RLS helpers | 2 |
| Identity | `audit` | Append-only audit events, security events, actor/tenant/request correlation | 2 |
| Onboarding | `business` | 7-step registration, profiles, mandatory logo, document engine, verification, themes | 3–4 |
| Onboarding | `branches` | Multi-branch management, branch-scoped access & sequences | 3/5 |
| Platform | `industries` | Industry registry, multi-industry assignment, default module mapping | 4 |
| Platform | `modules` | Module registry, version tracking, dependency resolver, tenant activation | 4 |
| Core ERP | `dashboard` | Real-time aggregated KPIs filtered by branch, date, fiscal year | 4–6 |
| Core ERP | `crm` | Customers, suppliers, addresses, credit limits, statements | 5 |
| Core ERP | `inventory` | Products, categories, variants, units, warehouses, batches, serials, stock movements | 5 |
| Core ERP | `sales` | Quotations, sales orders, sales, returns, refunds | 5 |
| Core ERP | `pos` | Point-of-sale checkout, shift/drawer sessions, receipt trigger | 5/7 |
| Core ERP | `purchases` | Purchase orders, goods receiving, supplier bills, purchase returns | 5 |
| Finance | `invoicing` | Fiscal-year & branch sequences, immutable snapshots, PDF/A4/A5/thermal, notes | 6 |
| Finance | `taxation` | Country compliance adapter interface, configurable tax rules with effective dates, Nepal rules | 6/10 |
| Finance | `accounting` | Chart of accounts, double-entry journals, reversals, GL, TB, P&L, BS, CF, period lock | 6 |
| Finance | `expenses` | Expense claims, categories, receipt attachments, approvals, recurring expenses | 6/8 |
| Finance | `payments` | Customer/supplier payments, allocations, refunds, gateway adapters | 6/10 |
| Workforce | `hr` | Employees, departments, designations, shifts, attendance, leave, holidays | 8 |
| Workforce | `payroll` | Salary structures, configurable country payroll rules, runs, payslips, GL posting | 8 |
| SaaS | `subscriptions` | Plans, limits, trials, renewals, grace periods, usage metering (separate from tenant sales) | 9 |
| SaaS | `admin` | Super Admin platform console, verification queue, audited break-glass support access | 9 |
| Shared | `notifications` | Multi-channel dispatch (in-app, email, SMS, push), preferences, retries | 8–9 |
| Shared | `reports` | Filterable financial/operational reports, PDF/Excel/CSV exports via Celery | 6/8 |
| Shared | `integrations` | External provider registry, encrypted credentials, webhooks, IRD/CBMS adapter shell | 10 |

Industry-specific modules (Phase 7) will live under `backend/app/industry_modules/<slug>/` (e.g., `retail`, `restaurant`, `education`, `healthcare`, `manufacturing`, `construction`, `hospitality`, `logistics`, `agriculture`, `consultancy`), each declaring a manifest, permissions, Alembic models, API router, and dependency edges.

### Module Dependency Rules

1. Route handlers (`router.py`) handle only HTTP parsing, auth/permission dependency checks, service calls, and schema serialization. Zero business logic or direct SQL in routers.
2. Services (`service.py`) own business rules and transaction orchestration (`db.commit()` / `savepoint`).
3. Repositories (`repository.py`) encapsulate SQLAlchemy queries and never accept caller-supplied `tenant_id` without matching the authenticated transaction context.
4. Cross-domain mutations happen through public domain service functions (or domain events persisted via an outbox table in later phases), never by reaching directly into another domain's private tables.

## 4. Database & Transaction Execution Model

See [ADR-0003](adr/0003-sync-vs-async-db-psycopg3.md).

- **Engine:** SQLAlchemy 2.x synchronous engine backed by **Psycopg 3** (`postgresql+psycopg://`).
- **Connection Pooling:** `pool_pre_ping=True`, bounded pool size/overflow configurable via environment variables.
- **Per-Request Transaction Lifecycle (Phase 2+):**
  1. FastAPI authenticates user and resolves authorized `tenant_id` from membership (never trusting request body/query `tenant_id`).
  2. Dependency opens a DB transaction and calls `SELECT set_config('app.current_tenant_id', :tid, true)` (transaction-local).
  3. All ORM/SQL statements execute inside that transaction under PostgreSQL RLS enforced for `erp_app` (`NOBYPASSRLS`).
  4. On commit or rollback, PostgreSQL automatically clears the transaction-local GUC — safe for connection pooling and PgBouncer transaction pooling.
- **Celery Tasks:** Every tenant task receives `tenant_id` and `actor_user_id` explicitly in its payload/headers, validates membership/active tenant status, opens a fresh transaction, and calls the exact same `set_tenant_context()` helper.

## 5. Country & Tax Compliance Adapter Pattern

See [ADR-0005](adr/0005-nepal-compliance-adapter.md).

Core ERP domains never contain hardcoded `country == "NP"` branches or hardcoded tax rates (`13%`, etc.). Instead:

- `TaxationAdapter` protocol defines: tax ID validation (PAN/VAT), fiscal year boundary resolution (including BS/AD mapping metadata for Nepal), applicable tax rule lookup by effective date, invoice legal field requirements, sales/purchase register formatting, and optional government sync hooks (e.g., IRD/CBMS).
- `PaymentProviderAdapter` protocol defines: initiation, server-side verification, webhook signature verification, idempotent event parsing, refund handling.

## 6. AI-Ready Design Hooks

Without adding speculative AI bloat in Phase 1, domain events, normalized transactional tables, strict double-entry journals, and clean REST OpenAPI schemas ensure future AI capabilities (anomaly detection, OCR invoice/document intake, conversational BI grounded in authorized read-only tenant queries, cash-flow forecasting) can plug in strictly *behind* the same RLS and RBAC boundary.

## 7. Frontend Architecture (`frontend/`)

- **Next.js App Router + TypeScript** (`strict: true`).
- **Same-origin API Proxy:** Next.js `rewrites` route `/api/v1/:path*` to `INTERNAL_API_URL` (FastAPI), eliminating unnecessary CORS preflights and keeping future `HttpOnly` refresh cookies first-party.
- **State Separation:** Server state via **TanStack Query**; form state via **React Hook Form + Zod**; theme/UI state via React context driving CSS custom properties (`--tenant-primary`, `--tenant-secondary`, `--tenant-accent`, `--tenant-background`, `--tenant-surface`, `--tenant-text`).
- **Dynamic Branding Safety:** Tenant logo/theme values are sanitized hex/color tokens verified for WCAG contrast before injection into CSS variables; no arbitrary raw CSS injection from tenants.
- **Zero Fake UI:** Phase 1 renders only genuine platform foundation telemetry and honest roadmap status.

## 8. Object Storage Layout

S3-compatible bucket layout (MinIO locally, AWS S3 / R2 / self-hosted MinIO in production):

```text
{bucket}/tenants/{tenant_id}/branding/logo/{file_uuid}.{ext}
{bucket}/tenants/{tenant_id}/documents/{doc_type}/{file_uuid}.{ext}
{bucket}/tenants/{tenant_id}/invoices/{fiscal_year}/{invoice_uuid}.pdf
{bucket}/tenants/{tenant_id}/expenses/{expense_uuid}/{file_uuid}.{ext}
{bucket}/tenants/{tenant_id}/exports/{job_uuid}/{file_uuid}.{ext}
{bucket}/platform/announcements/{file_uuid}.{ext}
```

Files are private by default and served exclusively via backend-authorized short-lived pre-signed URLs or authenticated streaming after MIME/permission/tenant checks.

## 9. Deployment & Scaling Evolution

1. **Stage 1 (Launch / Phase 13):** Single/paired Linux VMs running Docker Compose (Nginx, FastAPI Uvicorn/Gunicorn workers, Celery worker + beat, managed or replicated PostgreSQL 17 with WAL archiving, Redis, S3 storage).
2. **Stage 2 (Thousands of tenants):** Stateless horizontal API and Celery scaling, PgBouncer transaction pooling, read replica for heavy analytics/reports, dedicated Celery queues (`critical_invoices`, `exports`, `notifications`, `integrations`).
3. **Stage 3 (Selective extraction):** Extract PDF generation, notifications, or external compliance sync services only when measured throughput or isolation justifies operational overhead.
