# Project Status — Universal ERP SaaS Platform

**Last Updated:** 2026-12-23  
**Active Milestone:** Phases 0–13 + Industry Platform Selection (`0014`) + Brevo Email OTP (`0015`) Implemented & CI Verified (`3a6bb0d`)

---

## Completed Phases

### Phase 0 — Discovery & Architecture (Complete)
- Full architectural blueprint and ADRs (`docs/adr/0001`–`0005`).

### Phase 1 — Infrastructure & Project Foundation (Complete)
- FastAPI modular monolith (`/api/v1/`), SQLAlchemy 2.x + Psycopg 3, Alembic (`0001_initial_foundation`), least-privilege PostgreSQL roles (`erp_app`, `erp_migrator` both `NOSUPERUSER`, `NOBYPASSRLS`), Redis tenant-scoped keys, Celery JSON-only worker, structlog JSON logging, security headers, Docker Compose, GitHub Actions CI.

### Phase 2 — Authentication & Multi-Tenant Security (Complete)
- Migration `0002_auth_and_multitenancy_rls`: identity tables, `tenants`, `tenant_users`, `tenant_audit_events`, fail-closed `app_current_tenant_id()` / `app_current_user_id()`, `ENABLE + FORCE ROW LEVEL SECURITY`.
- Argon2id, JWT/refresh token rotation + family reuse detection, `HttpOnly` cookie CSRF check, Redis rate limit/lockout, encrypted TOTP MFA base, workspace switching, membership RBAC, Celery `tenant_task_session()`.

### Phase 3 — Business Registration & Onboarding System (Complete)
- Migration `0003_business_onboarding`: `users.is_platform_admin`, verified `app_is_platform_admin()`, geo/industry/requirement catalogs, 8 RLS-protected onboarding tables + `outbox_events`.
- Private S3 storage adapter, PNG/JPEG magic-byte + bomb-cap + crop + EXIF-strip + malware scan hook, Nepal/generic compliance adapters, 7-step `/onboarding` wizard, `/onboarding/status`, `/admin/onboarding` queue with atomic idempotent activation.

### Phase 4 — Dynamic Branding Engine & Universal Module Activation (Complete)
- Migration `0004_branding_and_modules`: `tenants.plan_tier`, reused `industries`, 7 registry/branding/activation tables seeded with 78 modules, 49 DAG edges, and 10 industries; `FORCE RLS`.
- Pillow safe dominant-color extraction + WCAG 2.1 AA light/dark palettes + `--brand-*`/`--tenant-*` CSS vars + versioned tenant Redis cache.
- 3-color DFS cycle detection, transitive DAG activation, `PLAN_RANK` enforcement, safe deactivation blocking active dependents, dynamic `AppShell` sidebar, `/settings/branding`, `/settings/modules`, `/admin/modules`.

### Phase 5 — Core ERP Modules & Business Operations (Complete)
- **Dependencies added:** `reportlab==4.5.1`, `openpyxl==3.1.5` (backend); `recharts` (frontend).
- **Database (`0005_core_erp_operations`):** 36 tenant-owned tables covering products/services/variants/images/units/categories/brands, warehouses/locations, inventory balances/cost layers/reservations/transfers, immutable `inventory_movements` ledger, customers/addresses/suppliers/`party_payments`, quotations/orders/sales documents/returns, purchase documents/GRNs/returns, expense categories/expenses, `business_document_sequences`, and immutable `business_document_snapshots`. All protected with `ENABLE + FORCE ROW LEVEL SECURITY` (`inventory_movements` and `business_document_snapshots` are strictly append-only with `UPDATE`/`DELETE` denied in RLS), `erp_app` DML grants, and updated `module_registry.route_path` entries pointing at live pages.
- **Shared Primitives:** `app/core/money.py` (strict `Decimal`, tax-inclusive/exclusive, WAC), `app/core/sequences.py` (atomic PG `INSERT..ON CONFLICT DO UPDATE` numbering), `app/core/erp_deps.py` (`authorize_module_and_permission()` enforcing Phase 4 module activation + RBAC + RLS), `app/core/pdf_engine.py` (XML-escaped branded ReportLab A4 PDF engine from immutable snapshots).
- **Backend APIs:** `/api/v1/products*`, `/api/v1/inventory*`, `/api/v1/warehouses*`, `/api/v1/customers*`, `/api/v1/suppliers*`, `/api/v1/sales*`, `/api/v1/quotations*`, `/api/v1/orders*`, `/api/v1/purchases*`, `/api/v1/expenses*`, `/api/v1/dashboard/*`.
- **Frontend Pages (Next.js 15.5):** `/dashboard` (live Recharts analytics + date presets), `/products`, `/inventory`, `/customers`, `/suppliers`, `/sales`, `/purchases`, `/expenses`.
- **Docs created (12):** `CORE_ERP_ARCHITECTURE.md`, `PRODUCT_MANAGEMENT.md`, `INVENTORY_MANAGEMENT.md`, `WAREHOUSE_MANAGEMENT.md`, `CUSTOMER_MANAGEMENT.md`, `SUPPLIER_MANAGEMENT.md`, `SALES_MANAGEMENT.md`, `PURCHASE_MANAGEMENT.md`, `QUOTATION_ORDER_MANAGEMENT.md`, `EXPENSE_MANAGEMENT.md`, `DOCUMENT_GENERATION.md`, `PHASE_5_API_DOCUMENTATION.md`.

### Phase 6 — Advanced Accounting, Finance, Tax & Automated Invoicing (Complete)
- **Database (`0006_accounting_tax_invoicing`):** 29 tenant-owned tables (`account_groups`, `chart_of_accounts`, `fiscal_years`, `accounting_periods`, `journal_entries`, `journal_lines`, `account_balances`, `financial_closing_records`, `accounting_audit_logs`, `bank_accounts`, `cash_accounts`, `bank_reconciliations`, `bank_transactions`, `customer_payments`, `supplier_bills`, `supplier_payments`, `payment_allocations`, `asset_categories`, `fixed_assets`, `depreciation_entries`, `tax_categories`, `tax_rates`, `tax_transactions`, `invoice_sequences`, `invoice_templates`, `customer_invoices`, `customer_invoice_items`, `credit_notes`, `debit_notes`). Protected by `ENABLE + FORCE ROW LEVEL SECURITY`, append-only RLS policies on `accounting_audit_logs` & `tax_transactions`, DB-level `ck_journal_posted_balanced`, and PostgreSQL immutability triggers (`trg_journal_entries_immutable`, `trg_journal_lines_immutable`, `trg_customer_invoices_immutable`). Module registry routes updated to `/accounting`, `/invoices`, `/tax`, `/reports`.
- **Backend Services:** `app/accounting/service.py` (CoA + industry templates, fiscal years/periods, year-end closing, double-entry journal engine, idempotent Phase 5 hooks for sales/returns/GRN/expenses), `app/accounting/ar_ap_service.py`, `app/accounting/banking_service.py`, `app/accounting/assets_service.py`, `app/taxation/service.py` (effective-dated Nepal-first tax engine), `app/payments/adapters.py` (HMAC-SHA256 verification stubs for eSewa/Khalti/Fonepay — no simulated payments), `app/invoicing/service.py` (transaction-safe sequences, immutable snapshots, credit/debit notes, A4/A5/thermal PDFs, SHA-256 share tokens), `app/reports/service.py` (TB/GL/P&L/BS/CF/Inventory Valuation + CSV/XLSX/PDF exports), `app/workers/tasks/accounting.py`.
- **Backend APIs (50 new OpenAPI paths, 170 total):** `/api/v1/accounting/*`, `/api/v1/tax/*`, `/api/v1/invoices/*`, `/api/v1/reports/*`.
- **Frontend Pages (Next.js 15.5):** `/accounting` (8-tab suite: Overview, CoA, Journals, AR, AP, Bank & Cash/Reconciliation, Fiscal Years, Fixed Assets), `/invoices` (Invoices & Template Editor), `/tax` (Configuration & VAT Reports), `/reports` (6 financial reports with CSV/XLSX/PDF export).
- **Docs created/updated (12):** `ACCOUNTING_ENGINE.md`, `CHART_OF_ACCOUNTS.md`, `DOUBLE_ENTRY_ACCOUNTING.md`, `ACCOUNTS_RECEIVABLE.md`, `ACCOUNTS_PAYABLE.md`, `BANK_RECONCILIATION.md`, `TAX_ENGINE.md`, `NEPAL_TAX_CONFIGURATION.md`, `INVOICE_ENGINE.md`, `FINANCIAL_REPORTS.md`, `FISCAL_YEAR_MANAGEMENT.md`, `PHASE_6_API_DOCUMENTATION.md`.

### Phase 7 — Industry-Specific ERP Modules (7A–7J Complete)
- **Database (`0007_industry_erp_modules`):** 79 tenant-owned domain tables (including `industry_configurations`) covering all 10 industries, generated via SQLAlchemy `CreateTable` DDL with `ENABLE + FORCE ROW LEVEL SECURITY`, `erp_app` grants, append-only RLS policies on `clinical_access_logs` and `kitchen_order_status_history`, and `module_registry.route_path` updates pointing at live Next.js pages.
- **Backend Packages (`backend/app/industries/`):** `retail` (7A), `restaurant` (7B + authenticated tenant-isolated WebSocket KDS hub), `education` (7C + timetable conflict detection + parent/student authorization), `healthcare` (7D + strict RBAC + append-only clinical audit trail), `manufacturing` (7E + BOM/scrap/material issue/QC/FG receipt), `construction` (7F + budget vs. actual/site expenses), `hotel` (7G + `FOR UPDATE` double-booking prevention/housekeeping), `transport` (7H + maintenance/insurance/license expiry alerts), `agriculture` (7I + seasonal crops/harvests), `consultancy` (7J + timesheets/retainers/SLA tickets/GL billing).
- **Backend APIs (68 new OpenAPI paths, 238 total + KDS WebSocket):** `/api/v1/retail/*`, `/api/v1/restaurant/*`, `/api/v1/education/*`, `/api/v1/healthcare/*`, `/api/v1/manufacturing/*`, `/api/v1/construction/*`, `/api/v1/hotel/*`, `/api/v1/transport/*`, `/api/v1/agriculture/*`, `/api/v1/consultancy/*`.
- **Frontend Pages (Next.js 15.5):** `/retail`, `/restaurant` (live KDS WS), `/education`, `/healthcare`, `/manufacturing`, `/construction`, `/hotel`, `/transport`, `/agriculture`, `/consultancy`.
- **Docs created (12):** `RETAIL_ERP.md`, `RESTAURANT_ERP.md`, `EDUCATION_ERP.md`, `HEALTHCARE_ERP.md`, `MANUFACTURING_ERP.md`, `CONSTRUCTION_ERP.md`, `HOTEL_ERP.md`, `TRANSPORTATION_ERP.md`, `AGRICULTURE_ERP.md`, `CONSULTANCY_ERP.md`, `INDUSTRY_MODULE_ARCHITECTURE.md`, `INDUSTRY_API_DOCUMENTATION.md`.

### Phase 8 — Human Resource Management, Payroll & Workforce Management (8A–8G Complete)
- **Database (`0008_hr_payroll_workforce`):** 43 tenant-owned tables (`hr_settings`, `departments`, `designations`, `employees`, `employee_profiles`, `employee_contacts`, `employee_employment_history`, `employee_salary_history`, `employee_documents`, `employee_shifts`, `shift_assignments`, `hr_holidays`, `hr_attendance_records`, `attendance_corrections`, `leave_types`, `leave_policies`, `leave_balances`, `leave_applications`, `leave_approvals`, `hr_requests`, `hr_approvals`, `company_announcements`, `performance_cycles`, `employee_goals`, `performance_reviews`, `job_positions`, `job_applications`, `interviews`, `onboarding_tasks`, `in_app_notifications`, `hr_audit_logs`, `payroll_tax_rules`, `payroll_periods`, `salary_structures`, `salary_components`, `employee_salary_structures`, `payroll_runs`, `payroll_items`, `payroll_earnings`, `payroll_deductions`, `employee_loans`, `salary_advances`, `employee_payslips`). All 43 tables enforce `ENABLE + FORCE ROW LEVEL SECURITY` with `erp_app` grants; `hr_audit_logs` is append-only. `module_registry.route_path` updated (`employees` → `/hr`, `payroll` → `/payroll`).
- **Backend Packages:** `backend/app/hr/{models,service,biometric}.py` (documented biometric adapter Protocol only, no fabricated SDKs) and `backend/app/payroll/{models,service}.py` (strict `Decimal` + `NUMERIC(19,4)`, overnight shifts, leave workflows, versioned Nepal/global progressive tax slabs, PF/SSF contributions, duplicate run prevention, balanced Phase 6 GL posting, immutable payslip snapshots + ReportLab PDF, reversal calling `reverse_journal_entry()`).
- **Backend APIs (29 new OpenAPI paths, 267 total):** `/api/v1/hr/*` and `/api/v1/payroll/*` with granular RBAC (`hr:read`, `hr:write`, `hr:admin`, `hr:documents`, `hr:leave_approve`, `hr:self`, `hr:reports`, `hr:reports_export`, `payroll:read`, `payroll:process`, `payroll:approve`, `payroll:reverse`, `payroll:tax_config`). `member` receives `hr:self` only; `viewer` does not receive `hr:self`.
- **RLS Bug Fix Across Codebase:** Live PG17 verification under `FORCE RLS` caught `session.refresh(obj)` failing after `session.commit()` clears transaction-local `app.current_tenant_id`; fixed 80 occurrences across `backend/app/` (`accounting/ar_ap_service.py`, `auth/service.py`, `hr/service.py`, `payroll/service.py`, `industries/*/service.py`, `api/v1/hr.py`) by reordering to `flush(); refresh(); commit()`.
- **Frontend Pages (Next.js 15.5):** `/hr` (Dashboard, Employees, Departments/Designations, Shifts & Attendance, Leave Management, Recruitment, Performance, Self-Service) and `/payroll` (Periods & Runs, Tax Rules, Loans/Advances, Payslips).
- **Docs created (9):** `HR_ARCHITECTURE.md`, `HR_DATABASE_DESIGN.md`, `PAYROLL_CALCULATIONS.md`, `NEPAL_PAYROLL_CONFIGURATION.md`, `HR_API_DOCUMENTATION.md`, `HR_ADMIN_GUIDE.md`, `EMPLOYEE_SELF_SERVICE.md`, `HR_TESTING_GUIDE.md`, `HR_DEPLOYMENT_GUIDE.md`.

### Phase 9 — CRM, Sales Pipeline, Customer Support & Marketing Automation (9A–9F Complete)
- **Database (`0009_crm_pipeline_support`):** 43 tenant-owned tables (`crm_settings`, `crm_lead_sources`, `crm_leads`, `crm_lead_capture_forms`, `crm_lead_form_submissions`, `crm_lead_assignments`, `crm_lead_scoring_rules`, `crm_lead_score_history`, `crm_pipelines`, `crm_pipeline_stages`, `crm_opportunities`, `crm_opportunity_stage_history`, `crm_customer_contacts`, `crm_customer_segments`, `crm_customer_tags`, `crm_customer_tag_assignments`, `crm_activities`, `crm_tasks`, `crm_task_comments`, `crm_meetings`, `crm_communication_templates`, `crm_communication_logs`, `crm_marketing_campaigns`, `crm_campaign_contacts`, `crm_campaign_attributions`, `crm_email_lists`, `crm_email_subscriptions`, `crm_email_suppressions`, `crm_email_campaigns`, `crm_ticket_categories`, `crm_sla_policies`, `crm_escalation_rules`, `crm_support_tickets`, `crm_ticket_messages`, `crm_ticket_attachments`, `crm_sla_events`, `crm_knowledge_categories`, `crm_knowledge_articles`, `crm_knowledge_article_feedback`, `crm_customer_feedback`, `crm_automation_rules`, `crm_automation_executions`, `crm_audit_logs`). All 43 tables enforce `ENABLE + FORCE ROW LEVEL SECURITY` with `erp_app` grants; 4 tables are append-only (`crm_audit_logs`, `crm_lead_score_history`, `crm_opportunity_stage_history`, `crm_automation_executions`). `module_registry.route_path` updated (`crm` → `/crm`).
- **Backend Modules:** `backend/app/crm/{engagement_models,adapters,engagement_service,marketing_service,support_service,automation_service}.py` and RLS-scoped Celery jobs `backend/app/workers/tasks/crm.py`. Reuses existing `customers`, `quotations`, `orders`, `customer_invoices`, `customer_payments`, `in_app_notifications`, `departments`, and `next_document_number()`.
- **Backend APIs:** `app/api/v1/crm_phase9.py` (`/api/v1/crm/*` + rate-limited `/api/v1/crm-public/{tenant_id}/*`) and `app/api/v1/crm_portal.py` (`/api/v1/support-portal/*` strictly bound to `portal_user_id` customer ownership).
- **Frontend Pages (Next.js 15.5):** `/crm` (8-tab suite: Dashboard, Leads, Sales Pipeline Kanban, Activities & Tasks, Marketing, Support & SLA, Knowledge Base, Automation & Reports) and `/support-portal`.
- **Docs created (6):** `CRM_ARCHITECTURE.md`, `CRM_DATABASE_DESIGN.md`, `CRM_API_DOCUMENTATION.md`, `CRM_LEAD_PIPELINE_GUIDE.md`, `CRM_SUPPORT_AUTOMATION_GUIDE.md`, `CRM_SECURITY_DEPLOYMENT.md`.

### Phase 10 — Project Management, Workflow Automation, Document Management & Business Collaboration (10A–10G Complete)
- **Database (`0010_projects_dms_workflows`):** 36 tenant-owned tables (`pm_*`, `dms_*`, `collab_*`, `wf_*` prefixes avoiding collision with Phase 7F Construction & 7J Consultancy). All 36 tables enforce `ENABLE + FORCE ROW LEVEL SECURITY` with `erp_app` grants; 5 tables are append-only (`pm_activity_logs`, `pm_audit_logs`, `dms_document_access_logs`, `dms_signature_events`, `wf_approval_records`).
- **Backend Packages:** `backend/app/projects/{models,service}.py`, `backend/app/dms/{models,service,signature_adapter}.py`, `backend/app/workflows/{models,service}.py`, `backend/app/workers/tasks/projects.py`. Reuses private S3 storage, `validate_and_sanitize_document()`, `next_document_number()`, `export_rows_csv()`, `customers`, `expenses`, `departments`, `employees`, and `in_app_notifications`.
- **Backend APIs:** `app/api/v1/projects_dms_wf.py` mounting `/api/v1/projects/*`, `/api/v1/dms/*`, `/api/v1/collab/*`, and `/api/v1/workflows/*`.
- **Frontend Pages (Next.js 15.5):** `/projects`, `/documents`, `/workflows`.
- **Docs created (4):** `PHASE_10_ARCHITECTURE.md`, `PHASE_10_DATABASE_DESIGN.md`, `PHASE_10_API_DOCUMENTATION.md`, `PHASE_10_SECURITY_DEPLOYMENT.md`.

### Phase 11 — Supply Chain Management, Procurement, Warehouse Operations & Logistics (11A-11G Complete)
- **Database (`0011_supply_chain_procurement`):** 31 tenant-owned tables (`scm_*` prefix reusing Phase 5 `suppliers`, `products`, `warehouses`, `inventory_balances`, `purchase_documents`, `goods_receipts`, `stock_transfers`, Phase 6 `supplier_bills`, and Phase 7H `vehicles`/`drivers`). All 31 enforce `ENABLE + FORCE ROW LEVEL SECURITY` with `erp_app` grants; 3 are append-only (`scm_audit_logs`, `scm_stock_transfer_events`, `scm_shipment_events`).
- **Backend Package:** `backend/app/scm/{models,adapters,service}.py` (strict `Decimal` landed-cost allocation, 3-way matching, replenishment recommendations, transparent statistical forecasting, batch/serial/expiry tracking, count reconciliation, unconfigured 3PL logistics adapter).
- **Backend APIs:** `app/api/v1/scm.py` mounting `/api/v1/scm/*` (with `scm:banking_read` redacting supplier banking details) and strictly scoped `/api/v1/supplier-portal/*`.
- **Frontend Pages (Next.js 15.5):** `/scm` and `/supplier-portal`.
- **Docs created (4):** `PHASE_11_ARCHITECTURE.md`, `PHASE_11_DATABASE_DESIGN.md`, `PHASE_11_API_DOCUMENTATION.md`, `PHASE_11_SECURITY_DEPLOYMENT.md`.

### Phase 12 — Business Intelligence, Executive Dashboards, Data Warehouse & AI Insights (12A-12G Complete)
- **Database (`0012_bi_warehouse_analytics_ai`):** 27 tenant-owned tables (`bi_*` incl. `bi_fact_daily_financials`, `bi_fact_sales_summary`, `bi_fact_inventory_snapshots`). All 27 enforce `ENABLE + FORCE ROW LEVEL SECURITY` with `erp_app` grants; 3 are append-only (`bi_kpi_snapshots`, `bi_data_lineage_records`, `bi_analytics_audit_logs`).
- **Backend Package:** `backend/app/bi/{models,ai_adapter,service}.py` and RLS-scoped Celery task `backend/app/workers/tasks/bi.py`. Reads authoritative totals directly from Phases 5-11 tables without competing financial engines; strict `Decimal` math; transparent statistical moving-average forecasting w/ holdout MAE; prompt-injection-guarded read-only AI adapter (`parse_nl_analytics_intent()`).
- **Backend APIs:** `app/api/v1/bi.py` mounting `/api/v1/bi/*` with granular RBAC (`bi:read`, `bi:executive`, `bi:finance`, `bi:sales`, `bi:hr`, `bi:inventory`, `bi:projects`, `bi:builder`, `bi:export`, `bi:forecast`, `bi:ai`, `bi:admin`).
- **Frontend Page (Next.js 15.5):** `/bi` (Executive Dashboard, Domain Analytics, Data Warehouse & ETL refresh, Statistical Forecasting, AI Business Insights).
- **Docs created (3):** `PHASE_12_BI_ARCHITECTURE.md`, `PHASE_12_API_DOCUMENTATION.md`, `PHASE_12_SECURITY_DEPLOYMENT.md`.

---

## Verification Results (Latest Phase 12 Run)

| Check | Result | Notes |
| --- | --- | --- |
| `uv run ruff check app tests` | PASS (`exit 0`) | `All checks passed!` (`0` errors) |
| `uv run pytest tests/unit -v` | PASS (`exit 0`) | **78 passed**, 7 warnings (`2.23s`) — includes 5 Phase 12 tests (`test_phase12_bi.py`) |
| `alembic upgrade head` (live PG17) | PASS (`exit 0`) | Migrated to `0012_bi_warehouse_analytics_ai (head)` |
| Live PG17 RLS & BI verification (`erp_app`) | PASS (`exit 0`) | **27/27** tables `FORCE RLS`, idempotent ETL & lineage/quality, forecast w/ MAE, prompt injection blocked (`AI_QUERY_BLOCKED`), append-only RLS blocked `UPDATE`/`DELETE`, Tenant B sees `0` rows |
| `npm run typecheck` / `lint` / `build` | PASS (`exit 0`) | Next.js 15.5.31 — verified with `/bi` |

### Phase 13 — SaaS Platform Administration, Subscription Billing, White-Labeling & Production Deployment (13A-13G Complete)
- **Database (`0013_saas_admin_subscriptions`):** 31 tables (`subscription_*`, `platform_*`, `trial_records`, `tenant_usage_*`, `tenant_lifecycle_events`, `tenant_retention_policies`, `tenant_deletion_requests`, `tenant_custom_domains`, `tenant_branding_settings`). All 31 enforce `ENABLE + FORCE ROW LEVEL SECURITY`; 11 platform-only tables strictly enforce `app_is_platform_admin()` (requiring both `app.current_admin_mode = 'on'` AND `users.is_platform_admin = true`); 3 tables are append-only (`subscription_history`, `tenant_lifecycle_events`, `platform_admin_audit_logs`).
- **Backend Packages:** `backend/app/subscriptions/{models,payment_adapters,service}.py` (configurable plans, entitlements, trials, billing cycles, separate subscription invoices, HMAC-SHA256 webhook verification shells for eSewa/Khalti/ConnectIPS/Fonepay/Stripe/PayPal, refunds, idempotent usage quotas, custom domains pending DNS+TLS) and `backend/app/admin/{models,service}.py` (Super-Admin Control Center, MRR/ARR revenue analytics, tenant suspend/reactivate without data loss, deletion requests, hashed API keys shown once, feature flags, announcements, platform support tickets, append-only audit logs).
- **Backend APIs:** `app/api/v1/super_admin.py` (`/api/v1/super-admin/*` using `require_platform_admin` + `set_platform_admin_context()`), `app/api/v1/subscriptions.py` (`/api/v1/subscriptions/*` and `/api/v1/payment-webhooks/{provider}`).
- **Frontend Pages (Next.js 15.5):** `/super-admin` (isolated control center) and `/billing` (tenant-facing subscription, invoices & custom domain UI) — **45/45 routes** built cleanly.
- **Production Operations & DR:** `docker-compose.prod.yml`, `docker-compose.azure.yml` (with self-contained `proxy` Nginx container for WebSocket KDS + immutable `sha-<12>` tagging), `infrastructure/nginx/{nginx.conf.prod,nginx.conf.azure,Dockerfile.azure}`, `.env.production.example`, `scripts/backup_postgres.sh` & `restore_postgres.sh` (live `pg_dump -Fc` verified: `2.0M`, `4,760` TOC entries), `infrastructure/monitoring/{prometheus.yml,alert_rules.yml}`, `.github/workflows/{deploy-prod.yml,deploy-azure.yml}`, `docs/AZURE_DEPLOYMENT_GUIDE.md` (incl. Hostinger custom domain DNS guide).
- **Docs created:** `PHASE_13_SAAS_ARCHITECTURE.md`, `PHASE_13_SAAS_API_DOCUMENTATION.md`, `PHASE_13_DR_RUNBOOK.md`, `PRODUCTION_DEPLOYMENT_CHECKLIST.md`.

### Post-Phase 13 Additions (Complete)
- **Industry-Based Platform Selection & Strict Module Access Control (`0014_industry_platforms_rbac`):** Centralized 20-platform registry (`industry_platforms`, `tenant_platform_configurations`, `platform_modules`, `user_platform_access`, `platform_access_audit_logs`, all `FORCE RLS`), 16 backend endpoints (`/api/v1/platforms*`, `/api/v1/auth/my-platforms`, `/api/v1/auth/select-platform`, `/api/v1/auth/switch-platform`, admin endpoints), frontend `/select-platform`, `/settings/platform`, `/admin/platforms`, `PlatformGuard`, and Flutter integration contract (`mobile/README.md`).
- **Brevo Email OTP Authentication (`0015_brevo_email_otp_auth`):** `email_otp_codes` table (HMAC-SHA256 hashed codes only, expiry/cooldown/attempt caps), 3 API endpoints (`/api/v1/auth/otp/*`), Brevo REST adapter (`backend/app/auth/brevo.py`), and `/auth` Email OTP UI (Sign In, Verify Email, Reset Password). Live Brevo inbox delivery still awaits `BREVO_API_KEY` in runtime env.
- **Latest Verified Metrics (`3a6bb0d`, CI #13 4/4 GREEN):** Alembic head `0015_brevo_email_otp_auth`, `395` public tables (`380` `ENABLE + FORCE RLS`), **`408`** OpenAPI paths, **`46`** `page.tsx` routes (`48/48` Next.js build routes), **`93`** unit tests, `mypy --strict` (`206` files), `ruff`, and **6/6** PG17+Redis integration suites (foundation + Phases 2–6).

---

## Pending Phases
None — Phases 0–13 + `0014` + `0015` are complete. Do not start Phase 14 without explicit authorization.

---

## Known Issues & Limitations
1. **Deployment not live yet:** Azure (`NamasteInfosys`) requires `az login` + provisioned PostgreSQL 17, Redis, private S3/R2 storage, GitHub OIDC secrets + `MIGRATION_DATABASE_URL`, and Hostinger DNS binding (`docs/AZURE_DEPLOYMENT_GUIDE.md`).
2. **External providers unconfigured:** `BREVO_API_KEY` is still unset locally; payment gateways (eSewa/Khalti/ConnectIPS/Fonepay/Stripe/PayPal), LLM, 3PL, e-signature, SMS/WhatsApp, Google Calendar/Outlook, CAPTCHA, ClamAV, and IRD/CBMS/SSF certification remain unconfigured.
3. **Test coverage gaps:** Automated CI integration tests currently cover foundation + Phases 2–6 (Phases 7–13, `0014`, and `0015` have unit tests + manual live PG17 checks). No Playwright E2E specs exist yet in `frontend/`.
4. **`mypy` host execution:** Blocked locally by Windows Application Control DLL policy; runs cleanly in Linux CI.
5. **Pillow 14 deprecation warning:** `color_engine.py:194` calls `rgba.getdata()` (works on Pillow 11–13).

## Next Phase
Ready for Azure staging deployment, Hostinger custom domain cutover, live `BREVO_API_KEY` verification, and expanding CI integration / Playwright E2E coverage.
