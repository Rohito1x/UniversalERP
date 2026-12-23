# REST API Specification & Standards

**Base Prefix:** `/api/v1/`  
**OpenAPI Schema:** `/api/openapi.json`  
**Interactive Docs (non-prod):** `/api/docs` (Swagger UI), `/api/redoc`

---

## 1. Global Conventions

- **Content Type:** `application/json; charset=utf-8` (except `multipart/form-data` uploads and binary PDF/Excel/CSV downloads).
- **ID Format:** UUID strings (version 4 or 7). Invalid UUIDs return `422 Unprocessable Entity` before touching database queries.
- **Currency & Decimals:** Monetary amounts and quantities are serialized as **strings** (e.g., `"12500.5000"`) or verified decimal-safe types in financial endpoints to avoid IEEE-754 float precision loss in JS clients.
- **Timestamps:** ISO-8601 UTC (`2026-12-22T16:04:00Z`).
- **Correlation Header:** Every request accepts or generates `X-Request-ID`, echoed on responses and attached to logs and error bodies.
- **Idempotency:** Critical mutating endpoints (`POST /invoices`, `POST /payments`, `POST /sales`, `POST /accounting/journals`, onboarding activation) require/support `Idempotency-Key` header persisted per `(tenant_id, route, key)`.
- **Tenant Resolution:** API requests **never** accept `tenant_id` from request body or query parameters for authorization. Starting in Phase 2, tenant context is resolved strictly from authenticated session membership (plus explicit validated `X-Tenant-Context` workspace selector checked against `tenant_users`).

## 2. Standard Error Envelope

All error responses (`4xx` and `5xx`) use a single uniform JSON structure — never raw stack traces or database errors:

```json
{
  "error": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "The requested resource was not found.",
    "details": [],
    "request_id": "9e1f6f1a-41b2-4e78-b6a3-0c1f35c8d2a1"
  }
}
```

For `422` validation errors, `details` contains safe field-level descriptions (`[{ "field": "email", "message": "Invalid email address" }]`) without echoing sensitive input values such as passwords.

## 3. Standard Pagination & Filtering

Collection endpoints return:

```json
{
  "items": [],
  "pagination": {
    "page": 1,
    "page_size": 25,
    "total_items": 142,
    "total_pages": 6
  }
}
```

Large append-only streams (`audit_logs`, `stock_movements`, `journal_entries`) additionally support cursor pagination (`?cursor=...&limit=50`). Maximum `page_size` is capped at `100` (exports run via async Celery jobs).

## 4. Implemented Endpoints (Phases 1–2)

### Health & Metadata (Phase 1)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/health/live` | Public | Liveness probe (process health only) |
| `GET` | `/api/v1/health/ready` | Public | Readiness probe verifying PostgreSQL (`SELECT 1`), Alembic revision, and Redis (`PING`) with latency ms |
| `GET` | `/api/v1/health/worker` | Public | Non-sensitive Celery broker/worker ping check (`?timeout=1.5`) |
| `GET` | `/api/v1/meta` | Public | Non-sensitive platform metadata |

### Authentication & MFA Foundation (Phase 2)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/auth/register` | Public | Register user with Argon2id password & hashed email verification token |
| `POST` | `/api/v1/auth/login` | Public | Rate-limited login issuing short-lived JWT + rotating refresh token (JSON & `HttpOnly` cookie) |
| `POST` | `/api/v1/auth/refresh` | Refresh token / cookie | Atomic rotation with family reuse detection + cookie `Origin` CSRF check |
| `POST` | `/api/v1/auth/logout` | Optional Bearer / cookie | Revokes current session & refresh token family, clears cookie |
| `POST` | `/api/v1/auth/forgot-password` | Public | Rate-limited enumeration-safe reset token creation |
| `POST` | `/api/v1/auth/reset-password` | Public | Single-use password reset + revokes all active sessions |
| `POST` | `/api/v1/auth/verify-email` | Public | Single-use email verification |
| `POST` | `/api/v1/auth/mfa/enroll` | Bearer | Generate & store Fernet-encrypted TOTP secret |
| `POST` | `/api/v1/auth/mfa/verify` | Bearer | Confirm TOTP code & enable MFA |
| `POST` | `/api/v1/auth/mfa/disable` | Bearer | Disable MFA (requires current password + TOTP code) |

### User Self-Service (Phase 2)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/users/me` | Bearer | Fetch authenticated user profile |
| `PUT` | `/api/v1/users/me` | Bearer | Update `full_name` / `phone` only (privileged flags immutable) |
| `GET` | `/api/v1/users/me/sessions` | Bearer | List own sessions (`is_current` flagged) |
| `DELETE` | `/api/v1/users/me/sessions/{session_id}` | Bearer | Revoke own session + its refresh tokens |
| `GET` | `/api/v1/users/me/login-history` | Bearer | Paginated login attempts for current user |
| `GET` | `/api/v1/users/me/devices` | Bearer | List known devices for current user |

### Tenants & Memberships (Phase 2)

| Method | Path | Auth / Role | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/tenants` | Bearer | List workspaces where user holds active membership |
| `GET` | `/api/v1/tenants/{tenant_id}` | Active member + active tenant | Get workspace detail under RLS context (`404` for outsider/removed, `403` for invited/suspended) |
| `POST` | `/api/v1/tenants/switch` | Active member + active tenant | Persist active workspace on session & issue fresh JWT carrying `tid` |
| `GET` | `/api/v1/tenants/{tenant_id}/members` | Active member | List non-removed members |
| `POST` | `/api/v1/tenants/{tenant_id}/members/invite` | `owner` or `admin` | Invite existing registered user (`owner` role restricted to owners) |
| `PUT` | `/api/v1/tenants/{tenant_id}/members/{user_id}` | `owner` or `admin` | Update role/status (blocks self-modification, non-owner altering owners, last-owner loss) |
| `DELETE` | `/api/v1/tenants/{tenant_id}/members/{user_id}` | `owner` or `admin` | Soft-remove membership (blocks non-owner removing owners, last-owner removal) |

### Business Onboarding, Logo & Legal Documents (Phase 3)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/onboarding/reference-data` | Bearer | Countries, Nepal provinces/districts/municipalities, industries, business types |
| `POST` | `/api/v1/onboarding/applications` | Bearer | Start draft onboarding application (`tenants.status='pending'`) |
| `GET` | `/api/v1/onboarding/applications/me` | Bearer | Resume/read owner's current application |
| `PUT` | `/api/v1/onboarding/applications/me` | Bearer | Save draft updates (locked outside editable statuses) |
| `POST` | `/api/v1/onboarding/applications/me/submit` | Bearer | Validate mandatory logo, required docs, tax rules & submit |
| `GET` | `/api/v1/onboarding/applications/me/status` | Bearer | Owner verification status dashboard (excludes `internal_notes`) |
| `POST` | `/api/v1/onboarding/logo` | Bearer | Upload/replace sanitized PNG/JPEG logo (with optional crop) |
| `GET` | `/api/v1/onboarding/logo` | Bearer | Active logo metadata (no raw `storage_key`) |
| `GET` | `/api/v1/onboarding/logo/content` | Bearer | Private authenticated logo byte stream (`nosniff`, audited) |
| `DELETE` | `/api/v1/onboarding/logo` | Bearer | Remove active logo while editable |
| `GET` | `/api/v1/onboarding/document-requirements` | Bearer | Dynamic document checklist by country, industry, business type |
| `POST` | `/api/v1/onboarding/documents` | Bearer | Upload/replace legal document (retains history) |
| `GET` | `/api/v1/onboarding/documents` | Bearer | List current + historical documents |
| `GET` | `/api/v1/onboarding/documents/{document_id}/content` | Bearer | Private document download (tenant-scoped, audited) |
| `DELETE` | `/api/v1/onboarding/documents/{document_id}` | Bearer | Mark document non-current (retains history) while editable |

### Admin Verification & Activation (Phase 3)

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/admin/onboarding/applications` | Platform Admin | Search/filter/paginate applications |
| `GET` | `/api/v1/admin/onboarding/applications/{id}` | Platform Admin | Full detail incl. `internal_notes` & history (audited) |
| `GET` | `/api/v1/admin/onboarding/applications/{id}/logo` | Platform Admin | Private applicant logo stream (audited) |
| `GET` | `/api/v1/admin/onboarding/documents/{id}/content` | Platform Admin | Private document download (audited) |
| `POST` | `/api/v1/admin/onboarding/applications/{id}/start-review` | Platform Admin | Move to `under_review` |
| `POST` | `/api/v1/admin/onboarding/applications/{id}/request-information` | Platform Admin | Request info (unlocks owner resubmission) |
| `POST` | `/api/v1/admin/onboarding/applications/{id}/approve` | Platform Admin | Atomic, idempotent tenant activation (no self-approval) |
| `POST` | `/api/v1/admin/onboarding/applications/{id}/reject` | Platform Admin | Reject with mandatory reason |
| `POST` | `/api/v1/admin/onboarding/applications/{id}/notes` | Platform Admin | Append internal note |
| `POST` | `/api/v1/admin/onboarding/documents/{id}/approve` | Platform Admin | Approve document |
| `POST` | `/api/v1/admin/onboarding/documents/{id}/reject` | Platform Admin | Reject document with mandatory reason |
| `GET/POST` | `/api/v1/admin/onboarding/document-requirements` | Platform Admin | Configure dynamic document requirement rules |

### Dynamic Branding, Modules & Industries (Phase 4)

See [PHASE_4_API_DOCUMENTATION.md](PHASE_4_API_DOCUMENTATION.md) for complete schemas and error codes.

| Method | Path | Auth / Role | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/branding` | Active member | Tenant branding, WCAG `light_theme`/`dark_theme`, CSS vars (Redis-cached) |
| `PUT` | `/api/v1/branding` | Owner / Admin | Manual hex colors & `theme_mode` override (`light`/`dark`/`system`) |
| `POST` | `/api/v1/branding/regenerate` | Owner / Admin | Re-extract palette from active private logo |
| `POST` | `/api/v1/branding/preview` | Authenticated | Stateless palette preview without DB mutation |
| `GET` | `/api/v1/branding/logo` | Active member | Private active workspace logo stream (`nosniff`, audited) |
| `POST` | `/api/v1/branding/logo` | Owner / Admin | Replace active logo & re-extract swatches |
| `GET` | `/api/v1/modules` | Active member | Full catalog annotated with workspace status, industry fit & plan eligibility |
| `GET` | `/api/v1/modules/available` | Active member | Inactive modules available to workspace |
| `GET` | `/api/v1/modules/active` | Active member | Active modules, dynamic nav, industries & caller permissions (Web + Flutter) |
| `POST` | `/api/v1/modules/{module_key}/activate` | Owner / Admin | Idempotent DAG activation enforcing plan entitlements |
| `POST` | `/api/v1/modules/{module_key}/deactivate` | Owner / Admin | Safe deactivation blocking core locks & active dependents |
| `GET/PUT` | `/api/v1/modules/{module_key}/configuration` | Member / Admin | Read or save safe non-executable JSONB config |
| `GET` | `/api/v1/industries` | Authenticated | Active industries & default module keys |
| `GET` | `/api/v1/industries/{industry_key}` | Authenticated | Industry details with mapped module catalog objects |
| `GET` | `/api/v1/industries/{industry_key}/modules` | Authenticated | Mapped modules for an industry |
| `GET/POST/PUT` | `/api/v1/admin/modules` (`/{module_id}`) | Platform Admin | Global module registry CRUD with DFS cycle detection |
| `GET/POST/PUT` | `/api/v1/admin/industries` (`/{industry_id}`) | Platform Admin | Global industry catalog & default mapping CRUD |

### Core ERP Operations (Phase 5)

See [PHASE_5_API_DOCUMENTATION.md](PHASE_5_API_DOCUMENTATION.md) for complete routes and RBAC/module-gating requirements:
`/api/v1/products*`, `/api/v1/inventory*`, `/api/v1/warehouses*`, `/api/v1/customers*`, `/api/v1/suppliers*`, `/api/v1/sales*`, `/api/v1/quotations*`, `/api/v1/orders*`, `/api/v1/purchases*`, `/api/v1/expenses*`, `/api/v1/dashboard/{summary,sales,purchases,inventory,expenses}`.

## 5. Planned Endpoints Roadmap (Phases 6–10)

### Core ERP (Phase 5)
- `GET/POST /api/v1/customers` · `GET/PUT /api/v1/customers/{id}` · `GET /api/v1/customers/{id}/statement`
- `GET/POST /api/v1/suppliers` · `GET/PUT /api/v1/suppliers/{id}` · `GET /api/v1/suppliers/{id}/statement`
- `GET/POST /api/v1/products` · `GET/PUT /api/v1/products/{id}`
- `GET /api/v1/inventory` · `POST /api/v1/inventory/transfer` · `POST /api/v1/inventory/adjust`
- `GET/POST /api/v1/sales` · `POST /api/v1/sales/quotations` · `POST /api/v1/sales/orders` · `POST /api/v1/sales/returns`
- `GET/POST /api/v1/purchases` · `POST /api/v1/purchases/orders` · `POST /api/v1/purchases/receive` · `POST /api/v1/purchases/returns`

### Invoicing, Payments, Tax & Accounting (Phases 6 & 10)
- `GET/POST /api/v1/invoices` · `GET /api/v1/invoices/{id}` · `GET /api/v1/invoices/{id}/pdf` · `POST /api/v1/invoices/{id}/cancel`
- `POST /api/v1/invoices/{id}/credit-notes` · `POST /api/v1/invoices/{id}/debit-notes`
- `GET/POST /api/v1/payments` · `POST /api/v1/payments/webhooks/{provider}`
- `GET/POST /api/v1/accounting/accounts` · `GET/POST /api/v1/accounting/journals` · `POST /api/v1/accounting/journals/{id}/reverse`
- `GET /api/v1/accounting/general-ledger` · `GET /api/v1/accounting/trial-balance` · `GET /api/v1/accounting/profit-loss` · `GET /api/v1/accounting/balance-sheet` · `GET /api/v1/accounting/cash-flow`
- `GET /api/v1/dashboard/summary` · `GET /api/v1/dashboard/sales` · `GET /api/v1/dashboard/expenses` · `GET /api/v1/dashboard/analytics`

### HR, Payroll, Reports & Super Admin (Phases 8–9)
- `/api/v1/hr/*`, `/api/v1/payroll/*`, `/api/v1/expenses/*`, `/api/v1/reports/*`, `/api/v1/notifications/*`, `/api/v1/subscriptions/*`
- `/api/v1/admin/dashboard`, `/api/v1/admin/businesses`, `/api/v1/admin/businesses/{id}/approve`, `/api/v1/admin/businesses/{id}/suspend`, `/api/v1/admin/modules`, `/api/v1/admin/subscriptions`, `/api/v1/admin/audit-logs`, `/api/v1/admin/support-access`
