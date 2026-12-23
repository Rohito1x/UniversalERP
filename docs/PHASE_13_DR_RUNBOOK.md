# Phase 13 Disaster Recovery (DR) Runbook

## Verified Production Baseline (2026-12-23)
- **Alembic Head:** `0012_bi_warehouse_analytics_ai`
- **Schema:** `358` public tables (`343` with `ENABLE + FORCE ROW LEVEL SECURITY`)
- **Least-Privilege Roles:** `erp_app` (`rolsuper=f, rolbypassrls=f`), `erp_migrator` (`rolsuper=f, rolbypassrls=f`)
- **Verified Backup:** `pg_dump -Fc` produced a `2.0M` archive with `4,760` TOC entries validated via `pg_restore --list`.

## Backup Procedure
Run daily (cron/systemd timer) on the production DB host or backup sidecar:
```bash
POSTGRES_DB=universal_erp POSTGRES_USER=postgres BACKUP_DIR=/var/backups/universal-erp \
  ./scripts/backup_postgres.sh
```
Copy `.dump` and `.sha256` files to an encrypted off-site private S3 bucket with versioning enabled.

## Restore Procedure (RPO/RTO)
1. Provision clean PostgreSQL 17 instance with `infrastructure/docker/postgres/init.sh` roles (`erp_app`, `erp_migrator`).
2. Verify SHA-256 and restore archive:
   ```bash
   ./scripts/restore_postgres.sh /var/backups/universal-erp/universal_erp_<STAMP>.dump universal_erp
   ```
3. Confirm `alembic current` matches the deployed application release.
4. Start `backend`, `celery-worker`, `frontend`, and `nginx`; verify `GET /api/v1/health/ready`.
5. Run smoke test verifying login, tenant isolation under `erp_app`, and private S3 document read.

## Rollback Strategy
- Always take a fresh `pg_dump -Fc` backup immediately prior to deploying a new image tag.
- Keep previous immutable Docker image tags in the container registry for fast rollback via `docker compose -f docker-compose.prod.yml up -d`.
