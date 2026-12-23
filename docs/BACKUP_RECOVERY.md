# Backup & Recovery Strategy

> **Implementation Phase:** Phase 12 (restore verification testing) & Phase 13 (automated production scheduling).

## Targets (Initial Planning Baselines)
- **RPO (Recovery Point Objective):** ≤ 15 minutes via PostgreSQL WAL archiving / PITR (nightly logical `pg_dump` alone is insufficient for financial SaaS).
- **RTO (Recovery Time Objective):** ≤ 2 hours to restore database, object storage pointers, and stateless app containers.

## Required Production Controls
1. Automated encrypted daily `pg_dump -Fc` + continuous encrypted WAL archiving to off-host geo-redundant object storage.
2. S3 object storage bucket versioning enabled for mandatory logos, legal documents, and issued invoice PDFs (never silently overwrite).
3. Separate backup encryption keys stored outside the database host.
4. Automated monthly restore drill restoring into an isolated container and running:
   - Row-count checks across core tables
   - `alembic current` verification
   - Double-entry balance check (`SUM(debit) = SUM(credit)` across all posted journals)
   - Tenant RLS isolation smoke test
   - Sample invoice PDF checksum verification
5. Documented step-by-step runbook updated after every restore drill.
