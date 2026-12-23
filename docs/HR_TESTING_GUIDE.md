# Phase 8 HR & Payroll Testing Guide

## Unit Tests (`backend/tests/unit/test_phase8_hr_payroll.py`)
Run from `backend/`:
```powershell
uv run ruff check app tests
uv run pytest tests/unit -v
```
Latest verified run: **57 passed, 7 warnings** (includes 6 Phase 8 unit tests covering overnight shift math, progressive Nepal tax slab computation with `Decimal`, PF/SSF calculations, and RBAC permission grants).

## Live PostgreSQL 17 RLS & Accounting Integrity Verification
Verified against PostgreSQL 17 (`universal_erp`, migrated to `0008_hr_payroll_workforce`) using the restricted `erp_app` role (`NOSUPERUSER`, `NOBYPASSRLS`):
- **FORCE RLS check:** 43/43 Phase 8 tables verified with `relrowsecurity = true` and `relforcerowsecurity = true`.
- **Duplicate payroll prevention:** Running payroll twice for the same employee and period is blocked.
- **Balanced GL posting:** Finalizing payroll posts a balanced Phase 6 journal (`dr = 55000.0000`, `cr = 55000.0000`, `net = 44250.0000`) and creates immutable payslip snapshots.
- **Append-only audit log:** `UPDATE` and `DELETE` against `hr_audit_logs` affect `0` rows under `erp_app`.
- **Cross-tenant isolation:** Tenant B sees `0` employees, `0` payroll runs, and `0` payslips created by Tenant A.
- **RLS commit/refresh regression fix:** 80 `session.commit()`-before-`session.refresh()` calls across `backend/app/` were reordered to `flush(); refresh(); commit()` so newly inserted rows remain visible inside transaction-local RLS context.

## Frontend Verification
Run from `frontend/`:
```powershell
npm run typecheck
npm run lint
npm run build
```
Latest verified run: TypeScript clean, ESLint clean, Next.js 15.5 production build **35/35 routes** including `/hr` and `/payroll`.

## Known Testing Gaps
- Full pytest Testcontainers integration suite for Phases 6–8 has not been re-run via pytest in this Windows session (PG17 verification was run directly against the live Docker PG17 container).
- `mypy` is blocked locally by Windows Application Control DLL policy and should run in Linux CI.
- Playwright E2E browser tests have not been executed on this host.
