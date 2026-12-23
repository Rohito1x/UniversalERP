# Phased Development Roadmap (Phases 0–13)

The platform is built strictly phase-by-phase. No phase advances until its acceptance criteria are met, verified by executed tests, and logged in [PROJECT_STATUS.md](../PROJECT_STATUS.md).

| Phase | Scope | Key Acceptance Gate | Status |
| --- | --- | --- | --- |
| **0** | Discovery & Architecture (ADRs, ERD, DB, API, Security, Tenant Isolation, Roadmap) | Core architecture docs complete & reviewed | Complete (this run) |
| **1** | Infrastructure & Foundation (Monorepo, FastAPI, PG17, SQLAlchemy 2.x, Psycopg 3, Alembic, Redis, Celery, Docker Compose, Next.js shell, CI, Tests) | Services start & pass health checks; baseline tests, lint, build pass | Complete |
| **2** | Authentication & Multi-Tenancy (Argon2id, JWT/refresh rotation, MFA base, sessions, tenants, memberships, RLS, isolation tests) | 2 test tenants prove full read/write/export isolation under `erp_app` | Complete |
| **3** | Business Onboarding & Verification (7-step flow, Nepal geo/PAN/VAT, mandatory logo, dynamic doc requirements, review workflow, activation) | Business cannot activate without valid logo & required legal docs | Complete |
| **4** | Dynamic Branding & Module Engine (logo color extraction, WCAG CSS tokens, light/dark, industry/module registries, DAG dependency resolver, dynamic sidebar) | 2 industries show distinct branded dashboards & active modules | Complete |
| **5** | Core Business Management (CRM, products, categories, units, warehouses, auditable stock movements, sales, purchases, quotations, orders, returns, branches) | Complete sales/purchase flows with exact stock movement reconciliation | Complete |
| **6** | Invoicing & Double-Entry Accounting (concurrent-safe numbering, snapshots, A4/A5/thermal PDF, tax engine, payments, CoA, balanced immutable journals, GL/TB/P&L/BS/CF) | Every invoice uses real snapshots; posted journals balance & reports reconcile | Complete |
| **7** | Industry-Specific Modules (10 independent modules: Retail, Restaurant, Education, Healthcare, Manufacturing, Construction, Hospitality, Logistics, Agriculture, IT/Consultancy) | Each module passes independent functional, permission & integration tests | Complete |
| **8** | HR, Payroll & Workforce Management (employees, attendance, leave, shifts, salary structures, payroll runs, payslips, approvals, Nepal config, ESS, recruitment, performance) | Payroll runs, approvals, RLS & GL postings reconcile | Complete |
| **9** | CRM, Sales Pipeline, Customer Support & Marketing Automation (leads, scoring, forms, pipelines, Customer 360, campaigns, consent, tickets, SLA, KB, automation) | Lead/pipeline/portal/unsubscribe/automation & RLS verified | Complete |
| **10** | Project Management, DMS, Collaboration & Workflow Engine (projects, tasks, DAG deps, timers, budgets, versioned DMS, approvals, e-sig foundation, workflows, recurring tasks) | Private access, DAG cycle prevention, workflow idempotency & RLS verified | Complete |
| **11** | Supply Chain Management, Procurement, Warehouse Operations & Logistics (suppliers, portal, PRs, RFQs, QC, batches/serials, replenishment, landed cost, logistics, 3-way match) | Supplier isolation, landed cost, 3-way match & RLS verified | Complete |
| **12** | Business Intelligence, Data Warehouse, Forecasting & AI Insights (executive dashboards, KPIs, ETL warehouse, lineage, forecasting w/ MAE, safe prompt-injection-guarded AI) | Authoritative reconciliation, ETL idempotency, prompt-injection block & RLS verified | Complete |
| **13** | Production Deployment (prod Compose, Nginx TLS/HSTS/rate limits, backup/restore scripts, Prometheus/alerts, deploy workflow, DR runbook, live RLS audit) | Prod Compose valid, backup verified, 343/343 FORCE RLS audited, runbook complete | Complete |
