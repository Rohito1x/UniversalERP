# Production Deployment Checklist (Phase 13)

- [x] Production Compose stack defined (`docker-compose.prod.yml`, validated via `docker compose config --quiet`).
- [x] Nginx TLS termination, HSTS, upload cap (`15m`), and auth/API rate limiting configured (`infrastructure/nginx/nginx.conf.prod`).
- [x] Environment template created without secrets (`.env.production.example`).
- [x] Backup & restore scripts created (`scripts/backup_postgres.sh`, `scripts/restore_postgres.sh`); live `pg_dump -Fc` + `pg_restore --list` verified (`2.0M`, `4,760` TOC entries).
- [x] Prometheus scrape & alert rules templated (`infrastructure/monitoring/prometheus.yml`, `alert_rules.yml`).
- [x] Manual-gate production workflow added (`.github/workflows/deploy-prod.yml`).
- [x] Live PostgreSQL 17 audit: `358` public tables, `343` with `ENABLE + FORCE ROW LEVEL SECURITY`, `erp_app` & `erp_migrator` strictly `NOSUPERUSER` + `NOBYPASSRLS`, `0` leftover test tenants.
- [ ] **Operator actions before live internet traffic:**
  - Replace `erp.example.com` and install real Let's Encrypt/CA TLS certificates.
  - Populate `.env.prod` from a secrets manager (never commit `.env.prod`).
  - Configure firewall exposing only TCP `80`/`443` publicly.
  - Enable external provider credentials (S3 prod bucket, email/SMS/WhatsApp, payment gateways, IRD/CBMS, LLM) only after formal verification.
  - Execute full Playwright E2E, Testcontainers pytest, and Linux CI `mypy` before opening to production tenants.
