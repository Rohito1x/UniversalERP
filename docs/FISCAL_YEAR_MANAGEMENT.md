# Fiscal Year & Period Management

Implemented in `backend/app/accounting/service.py`.

## Calendar Support
- Supports both **Gregorian** and **Nepal BS** (`Shrawan`–`Ashadh` labels) fiscal years per tenant.
- Not all tenants are forced onto the Nepal fiscal calendar.

## Controls
- `resolve_open_period()` blocks any journal posting into a `closed` or `locked` period or fiscal year (`409 PERIOD_CLOSED` / `FISCAL_YEAR_CLOSED`).
- Period status transitions (`open`, `closed`, `locked`) require `accounting:close` permission and are audited in `accounting_audit_logs`.
- Year-end closing (`POST /api/v1/accounting/fiscal-years/{id}/close`) computes net income across revenue and expense accounts, posts an idempotent closing journal transferring net income/loss to Retained Earnings (`3100`), writes a `financial_closing_records` entry, and closes all periods in that fiscal year.
