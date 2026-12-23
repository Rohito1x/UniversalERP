# Phase 10 Security, E-Signature & Deployment Guide

## Security Controls
- All 36 tables enforce `ENABLE + FORCE ROW LEVEL SECURITY` under restricted `erp_app`.
- Append-only RLS (`UPDATE`/`DELETE` denied) protects `pm_activity_logs`, `pm_audit_logs`, `dms_document_access_logs`, `dms_signature_events`, and `wf_approval_records`.
- Private project access enforces membership checks (`PRIVATE_PROJECT_DENIED`, HTTP `403`).
- Document storage uses existing private S3 storage with SHA-256 checksums, magic-byte validation, and tenant key prefix guards (`assert_key_belongs_to_tenant`). Never exposes public bucket URLs.
- New document versions reset `approval_status = 'draft'` so approved documents cannot be silently modified.
- **E-Signature Disclaimer:** `UnconfiguredESignatureAdapter` records SHA-256 document hashes with `provider_status = 'provider_unconfigured'`. It never claims an uploaded signature image is a legally binding digital signature or compliant with Nepal's Electronic Transactions Act without a verified external provider.
- **Workflows:** Declarative multi-stage definitions only — zero arbitrary code execution.

## Deployment
1. `alembic upgrade head` (`0010_projects_dms_workflows`)
2. `docker compose build backend frontend; docker compose up -d`
3. Verify `GET /api/v1/health/ready`, `/projects`, `/documents`, and `/workflows`.
