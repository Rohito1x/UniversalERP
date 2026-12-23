# Multi-Tenant Isolation Design

This document defines every isolation boundary required so thousands of independent businesses safely share the Universal ERP SaaS infrastructure.

## 1. Boundary Enforcement Matrix

| Layer | Mechanism | Failure Behavior | Phase |
| --- | --- | --- | --- |
| **HTTP Request** | Tenant resolved from authenticated `tenant_users` membership; body/query `tenant_id` ignored | `404` / `403` | Implemented (Phase 2) |
| **SQLAlchemy Session** | `set_tenant_context(session, tenant_id)` / `set_user_context(session, user_id)` via `set_config(..., ..., true)` | Raises `ValueError` on invalid UUID | Implemented (Phase 2) |
| **PostgreSQL Database** | `ENABLE + FORCE ROW LEVEL SECURITY` on `tenants`, `tenant_users`, `tenant_audit_events`; `erp_app` (`NOBYPASSRLS`) + fail-closed `app_current_tenant_id()` / `app_current_user_id()` | Returns 0 rows / blocks writes when unset or invalid | Implemented (Phase 2) |
| **Relational Integrity** | Composite FKs `FOREIGN KEY (tenant_id, parent_id) REFERENCES parent (tenant_id, id)` (`UNIQUE (tenant_id, id)` on `tenant_audit_events`) | DB constraint violation prevents cross-tenant link | Active from Phase 2+ |
| **Redis Cache / Locks** | Helper `build_tenant_key(tenant_id, *parts)` produces `erp:{env}:t:{tenant_id}:...` | Prevents raw key collisions across tenants | Implemented (Phase 1) |
| **Celery Background Jobs** | `tenant_task_session(tenant_id)` validates UUID, binds transaction-local context, verifies active tenant under RLS | Raises `TenantTaskContextError` if missing/invalid/suspended | Implemented (Phase 2) |
| **Object Storage (S3)** | Prefix `tenants/{tenant_id}/...` verified before issuing pre-signed URLs | `403` / `404` on key prefix mismatch | Phase 3 |
| **Reports & Exports** | Async job stores export under requesting tenant prefix + verifies requesting user's role & branch scope | Unauthorized export rejected before enqueue & download | Phases 6, 8 |
| **Web Frontend / Mobile** | Query cache keys prefixed with `activeTenantId`; cache cleared completely on workspace switch/logout; Android stores data partitioned per tenant | Zero cross-account cache bleed | Phases 3–4, 11 |

## 2. Transaction-Local Safety on Connection Reuse

We **never** use session-level `SET app.current_tenant_id = ...` because a pooled connection returned to the pool after an unhandled error could leak Tenant A's context into Tenant B's request.

Instead, `app/database/tenant_context.py` uses:

```sql
SELECT set_config('app.current_tenant_id', :tenant_id, true);
```

Passing `true` (`is_local = true`) scopes the setting strictly to the current PostgreSQL transaction. When the transaction commits or rolls back, PostgreSQL automatically clears the value.

## 3. Mandatory Automated Isolation Tests (Phase 2 & Phase 12)

Before Phase 2 is accepted, automated integration tests using two real tenants (Tenant A and Tenant B) on PostgreSQL with the `erp_app` role **must prove**:

1. Tenant A cannot `SELECT` Tenant B records by exact UUID.
2. Tenant A cannot `UPDATE` or `DELETE` Tenant B records.
3. Tenant A cannot `INSERT` a record specifying Tenant B's `tenant_id` (`WITH CHECK` failure).
4. Unset context returns **zero rows** (fail-closed) and rejects inserts.
5. Composite FK rejects attaching Tenant A's child record to Tenant B's parent record even if RLS were disabled.
6. Connection reuse immediately after Tenant A's request leaves `app.current_tenant_id` empty/unset.
7. Cross-tenant Redis keys and Celery jobs cannot read/modify the other tenant's state.
