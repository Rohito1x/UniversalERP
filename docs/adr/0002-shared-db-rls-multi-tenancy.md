# ADR-0002: Shared Database with PostgreSQL Row-Level Security (RLS)

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
The SaaS platform must safely host thousands of independent businesses without provisioning thousands of separate databases or risking accidental cross-tenant leakage.

## Decision
Use a **shared PostgreSQL 17 database** with mandatory `tenant_id` on every tenant-owned table, **composite `(tenant_id, id)` foreign keys**, `ENABLE + FORCE ROW LEVEL SECURITY`, transaction-local `set_config('app.current_tenant_id', :tid, true)`, and a dedicated non-superuser `erp_app` runtime role (`NOBYPASSRLS`).

## Consequences
- **Positive:** Cost-efficient scaling to thousands of tenants; single schema migration pipeline; defense-in-depth at DB engine level (fail-closed when GUC unset).
- **Negative:** Every query/task must execute inside a transaction that sets `app.current_tenant_id`; tests must run on real PostgreSQL (via Testcontainers), not SQLite.
