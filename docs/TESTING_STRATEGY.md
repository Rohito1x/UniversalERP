# Testing Strategy

## 1. Test Pyramid

| Layer | Tools | Scope | When Executed |
| --- | --- | --- | --- |
| **Unit** | `pytest` (backend), `vitest`/TS checks (frontend) | Config validation, log redaction, tenant key prefixing, Celery hardening, tax/decimal/journal invariants, DAG resolver | Every commit / CI |
| **Integration** | `pytest` + **Testcontainers** (`postgres:17-alpine`, `redis:7-alpine`) | Real SQL migrations (`upgrade head` → `downgrade base` → `upgrade head`), DB health checks, Redis roundtrips, Celery execution, repository queries | Every PR / CI |
| **Tenant Isolation** | `pytest` + `erp_app` (`NOBYPASSRLS`) role | Two-tenant CRUD/FK/export/Redis/Celery isolation matrix (Phase 2+) | Every PR / CI |
| **Concurrency** | `pytest` threaded/process workers against PostgreSQL | Concurrent invoice numbering (zero gaps/duplicates), simultaneous stock deductions, idempotent payment webhooks (Phases 5–6, 12) | Phase gate & nightly |
| **Security & Static** | `ruff`, `mypy`, `pip-audit`, `bandit`, `npm audit`, OWASP tests | Injection, XSS, CSRF, SSRF, privilege escalation, upload bombs, secret leaks | CI & Phase 12 |
| **Frontend Build / E2E** | `eslint`, `tsc --noEmit`, `next build`, Playwright (Phase 2+) | Rendering, accessibility, responsive views, real end-to-end flows | CI & Phase gates |
| **Disaster Recovery** | Automated restore scripts | Restore encrypted dump + WAL into clean container and validate ledger checksums | Phase 12–13 & scheduled |

## 2. Ground Rules

- Never claim a test passed without actually running it and capturing output.
- Never replace PostgreSQL RLS tests with SQLite mocks — PostgreSQL-specific behavior (`RLS`, `NUMERIC`, `SELECT ... FOR UPDATE`, triggers, composite FKs) **must** be tested on real PostgreSQL.
- Every bug fix must add a regression test reproducing the issue.
