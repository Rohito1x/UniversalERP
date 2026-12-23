# Basic Expense Management

Implemented in `backend/app/expenses/` and `/api/v1/expenses*`, paired with `/expenses` in Next.js.

## Capabilities

- Tenant-scoped `expense_categories` (`code`, `name`).
- Expense recording (`EXP-{FY}-{SEQ}`) with `amount`, `tax_amount`, computed `total_amount` (`Numeric(19,4)`), `expense_date`, `payment_method`, `vendor_name`, and notes.
- Editing locked to `draft` status only (`409 EXPENSE_LOCKED` afterward).
- Status workflow: `draft` → `submitted` → `approved` / `rejected` (`expenses:approve` permission required for approve/reject).
- Private receipt attachment upload (`POST /api/v1/expenses/{id}/receipt`) reusing Phase 3 magic-byte/PDF/image sanitization and private S3 storage.
- Branded A4 expense receipt PDF (`GET /api/v1/expenses/{id}/pdf`) rendered from immutable snapshot.

*Note: Full double-entry expense journal posting belongs to Phase 6.*
