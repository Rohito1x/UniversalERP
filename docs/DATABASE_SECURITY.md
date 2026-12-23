# Database Security & PostgreSQL RLS Policy Reference

**Migration Revision:** `0002_auth_and_multitenancy_rls`  
**Database Engine:** PostgreSQL 17

---

## 1. Database Role Separation

| Role | Flags (`pg_roles`) | Permitted Operations | Used By |
| --- | --- | --- | --- |
| `postgres` | Superuser | Bootstrap only (`infrastructure/docker/postgres/init.sh`) | Container initialization |
| `erp_migrator` | `NOSUPERUSER`, `NOBYPASSRLS`, `NOCREATEDB`, `NOCREATEROLE` | Schema owner, DDL (`CREATE`, `ALTER`, `DROP`) | Alembic migrations (`migrate` job) |
| `erp_app` | `NOSUPERUSER`, `NOBYPASSRLS`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION` | DML only (`SELECT`, `INSERT`, `UPDATE`, `DELETE`) on explicitly granted tables | FastAPI API & Celery workers |

Both `erp_app` and `erp_migrator` have `rolbypassrls = false`. Even table owners obey Row-Level Security because **`FORCE ROW LEVEL SECURITY`** is enabled on every tenant-scoped table.

## 2. Fail-Closed Context Helper Functions

Migration `0002` creates two `STABLE` PL/pgSQL helper functions:

- `app_current_tenant_id() RETURNS uuid` — reads `current_setting('app.current_tenant_id', true)`. Returns `NULL` if unset, empty, **or malformed (invalid UUID)**.
- `app_current_user_id() RETURNS uuid` — reads `current_setting('app.current_user_id', true)`. Returns `NULL` if unset, empty, **or malformed**.

Because PostgreSQL evaluates `col = NULL` as `UNKNOWN`, every RLS policy is **strictly fail-closed** when context is missing or invalid.

*(Marked `STABLE`, never `IMMUTABLE`, so PostgreSQL will not constant-fold context values across transactions.)*

## 3. Enforced RLS Policies (`0002_auth_and_multitenancy_rls`)

| Table | RLS Flags | `SELECT` | `INSERT` | `UPDATE` | `DELETE` |
| --- | --- | --- | --- | --- | --- |
| `tenants` | `ENABLE` + `FORCE` | `id = app_current_tenant_id()` OR user holds a row in `tenant_users` matching `app_current_user_id()` | `id = app_current_tenant_id()` | `id = app_current_tenant_id()` (`USING` + `WITH CHECK`) | `id = app_current_tenant_id()` |
| `tenant_users` | `ENABLE` + `FORCE` | `tenant_id = app_current_tenant_id()` OR `user_id = app_current_user_id()` | `tenant_id = app_current_tenant_id()` | `tenant_id = app_current_tenant_id()` (`USING` + `WITH CHECK`) | `tenant_id = app_current_tenant_id()` |
| `tenant_audit_events` | `ENABLE` + `FORCE` | `tenant_id = app_current_tenant_id()` | `tenant_id = app_current_tenant_id()` | `tenant_id = app_current_tenant_id()` (`USING` + `WITH CHECK`) | `tenant_id = app_current_tenant_id()` |

### Why No Infinite Recursion
`tenants_select_policy` checks `EXISTS (SELECT 1 FROM tenant_users ...)`, while `tenant_users_select_policy` references **only** `app_current_tenant_id()` and `app_current_user_id()`. There is no circular policy reference.

### Transaction-Local Safety on Pooled Connections
All context assignment uses `set_config(..., ..., true)` (`is_local = true`). On `COMMIT` or `ROLLBACK`, PostgreSQL automatically resets both GUCs to empty/unset before the connection returns to the SQLAlchemy pool.

> **Important ORM Pattern:** Always call `session.refresh(obj)` **before** `session.commit()` on RLS-protected tables; calling `refresh()` after `commit()` runs in a new transaction where `app.current_tenant_id` is already cleared.

## 4. Automated Verification

Run the real restricted-role PostgreSQL 17 RLS test suite:

```powershell
cd backend
uv run pytest -m integration tests/integration/test_phase2_auth_and_rls.py -v
```

This verifies as `erp_app_test` (`rolsuper=f`, `rolbypassrls=f`):
- Missing context → `0` rows visible, `INSERT` denied.
- Malformed UUID context → `NULL`, `0` rows visible, `INSERT` denied.
- Cross-tenant `SELECT` (including guessed UUID), `UPDATE` (`0` rows), `DELETE` (`0` rows), and `INSERT` (RLS violation).
- Exact same pooled backend PID (`pool_size=1, max_overflow=0`) after `commit()` retains `NULL` context.
- Background task helper `tenant_task_session()` isolates active tenants and blocks invalid/missing/suspended tenants.

## 5. Known Database Security Limitations
- Global identity tables (`users`, `user_sessions`, `refresh_tokens`, `login_history`, etc.) are intentionally not tenant-RLS-scoped because users span multiple businesses; access is strictly scoped by authenticated `user_id` inside service queries.
- `tenant_audit_events` currently permits RLS-scoped `UPDATE`/`DELETE` grants to `erp_app` so Phase 2 tests can verify cross-tenant write/delete denial at the RLS layer; append-only immutability triggers (`BEFORE UPDATE OR DELETE`) and `REVOKE UPDATE, DELETE` on audit tables will be added in Phase 6/9 hardening.
