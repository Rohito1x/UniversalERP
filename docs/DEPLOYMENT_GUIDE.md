# Deployment Guide

> **Current Scope:** Local development Docker Compose stack (Phase 1). Full hardened production deployment, TLS, Prometheus/Grafana dashboards, Sentry wiring, and CI/CD staging→production promotion are scheduled for **Phase 13**.

## Local Development Stack (`docker-compose.yml`)
Services:
- `postgres` (`postgres:17-alpine`) — initialized with `infrastructure/docker/postgres/init.sql` creating least-privilege `erp_app` (`NOBYPASSRLS`) and `erp_migrator` roles.
- `redis` (`redis:7-alpine`) — AOF enabled, password protected.
- `minio` (`cgr.dev/chainguard/minio:latest`) — S3-compatible local object storage (`9000` API, `9001` Console), hardened non-root image.
- `migrate` — one-shot container running `alembic upgrade head` using `MIGRATION_DATABASE_URL` (`erp_migrator`).
- `backend` — FastAPI via Uvicorn connecting as `erp_app`.
- `celery-worker` — Celery worker connecting as `erp_app` + Redis broker (JSON only).
- `frontend` — Next.js production/dev build proxying `/api/v1/*` to `backend:8000`.

## Production Topology Target (Phase 13 Checklist)
- Linux host(s) with firewall (`80`/`443` only exposed publicly).
- Nginx TLS termination (`infrastructure/nginx/nginx.conf.template`), HSTS, rate limits, request body size caps.
- Managed or replicated PostgreSQL 17 with TLS, WAL archiving, and PgBouncer transaction pooling.
- Dedicated Redis instance(s) separating broker vs cache persistence policies.
- S3-compatible private bucket with versioning + lifecycle rules + SSE encryption.
- Secrets injected via orchestrator/vault (never baked into images or `.env` in Git).
- Observability: Prometheus scrape targets, Grafana dashboards, Sentry DSN, structured JSON log aggregation.
