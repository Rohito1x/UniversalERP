# Phase 9 CRM Security & Deployment Guide

## Security Controls
- **RLS Isolation:** All 43 Phase 9 tables enforce `ENABLE + FORCE ROW LEVEL SECURITY` using `app_current_tenant_id()` under the restricted `erp_app` role (`NOSUPERUSER`, `NOBYPASSRLS`).
- **Append-Only History:** `UPDATE` and `DELETE` are denied in RLS on `crm_audit_logs`, `crm_lead_score_history`, `crm_opportunity_stage_history`, and `crm_automation_executions`.
- **Public Endpoint Hardening:** `/api/v1/crm-public/{tenant_id}/*` requires explicit tenant scope, enforces Redis IP rate limiting, checks honeypot spam fields, fails closed on unconfigured CAPTCHA, and exposes zero private CRM records.
- **Portal Isolation:** `/api/v1/support-portal/*` restricts every query/reply to the authenticated user's linked `customer_id`, blocks internal notes, and returns `403` for cross-customer access.
- **RBAC:** Enforced server-side via `authorize_module_and_permission(..., module_key="crm", ...)`.
- **RLS Session Safety:** All service mutations follow `flush(); refresh(); commit()` so newly inserted rows remain readable inside transaction-local RLS context.

## Deployment
1. Run `alembic upgrade head` to reach `0009_crm_pipeline_support`.
2. Rebuild and restart services: `docker compose build backend frontend; docker compose up -d`.
3. Verify `GET /api/v1/health/ready` reports `0009_crm_pipeline_support`, and `/crm` & `/support-portal` return HTTP 200.
4. Configure external email/SMS/WhatsApp/Calendar/CAPTCHA provider adapters only after obtaining verified merchant/API credentials.
