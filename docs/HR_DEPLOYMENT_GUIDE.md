# Phase 8 HR & Payroll Deployment Guide

## Prerequisites
- Phases 0–7 deployed and database migrated through `0007_industry_erp_modules`.
- PostgreSQL 17 with restricted `erp_app` and `erp_migrator` roles (`NOSUPERUSER`, `NOBYPASSRLS`).
- Redis 7, Celery worker, and MinIO / S3-compatible private object storage configured via `.env`.

## Database Migration
From `backend/` (or inside the backend container):
```powershell
uv run alembic upgrade head
```
Applies `0008_hr_payroll_workforce`, creating 43 tenant-owned tables with `ENABLE + FORCE ROW LEVEL SECURITY`, `erp_app` DML grants, append-only RLS policies on `hr_audit_logs`, and updating `module_registry.route_path` (`employees` → `/hr`, `payroll` → `/payroll`).

## Container Rebuild & Restart
From the repository root:
```powershell
docker compose build backend frontend
docker compose up -d
```
Ensure `celery-worker` also uses the rebuilt `universal-erp-backend:latest` image (restarted automatically by `docker compose up -d` when image changes).

## Post-Deployment Verification
1. Check backend readiness: `GET http://127.0.0.1:8005/api/v1/health/ready`.
2. Check OpenAPI schema exposes `/api/v1/hr/*` and `/api/v1/payroll/*` (267 total paths).
3. Verify frontend pages load: `http://127.0.0.1:3000/hr` and `http://127.0.0.1:3000/payroll`.
4. Confirm tenant owners configure `hr_settings`, versioned `payroll_tax_rules` (Nepal slabs are configurable, not hardcoded), and Chart of Accounts mappings before running production payroll.

## Operational Notes
- Do not commit `.env` or expose private S3 buckets publicly.
- Biometric attendance integrations use the documented adapter protocol in `backend/app/hr/biometric.py` — no vendor SDK is bundled until explicitly configured.
- No IRD/SSF government approval or direct submission integration is claimed in Phase 8.
