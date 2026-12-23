# Phase 12 BI Architecture & Data Warehouse

Phase 12 separates analytical warehouse models (`bi_*`, `bi_fact_*`) from transactional ERP tables while reading authoritative totals directly from Phases 5-11 (`sales_documents`, `purchase_documents`, `expenses`, `supplier_bills`, `customer_payments`, `inventory_balances`, `customers`, `suppliers`, `employees`, `pm_projects`, `pm_project_cost_records`, `crm_opportunities`, `crm_leads`).

## Core Components
- `backend/app/bi/models.py` — 27 normalized tenant-owned BI, warehouse, forecast, alert, FX, and audit tables (3 append-only: `bi_kpi_snapshots`, `bi_data_lineage_records`, `bi_analytics_audit_logs`).
- `backend/app/bi/service.py` — Approved dataset allowlist (`APPROVED_DATASETS`), KPI engine (`ALLOWED_KPI_CALC_KEYS`, zero arbitrary SQL), idempotent daily ETL refresh with lineage & quality validation, statistical moving-average forecasting w/ holdout MAE, multi-currency `Decimal` conversion, and safe AI insights.
- `backend/app/bi/ai_adapter.py` — Vendor-neutral `AiAnalyticsProviderAdapter` Protocol + prompt-injection filter (blocks SQL DDL/DML tokens, comments, `ignore previous`, `system prompt`, `password`, `secret_key`, `access_token`).
- `backend/app/workers/tasks/bi.py` — RLS-scoped Celery task `refresh_tenant_bi_warehouse`.
