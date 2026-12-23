# Financial Reports

Implemented in `backend/app/reports/service.py` and `backend/app/api/v1/reports.py`.

All reports derive strictly from posted (`posted` / `reversed`) double-entry journal lines and reconciled inventory balances.

## Available Reports
- `GET /api/v1/reports/trial-balance` (`is_balanced` invariant check)
- `GET /api/v1/reports/general-ledger` (filterable by account, date range, cost centre)
- `GET /api/v1/reports/profit-loss`
- `GET /api/v1/reports/balance-sheet` (includes current-year earnings and `is_balanced` check)
- `GET /api/v1/reports/cash-flow` (operating, investing, financing cash movements)
- `GET /api/v1/reports/inventory-valuation` (stock valuation + posted COGS)

## Export Formats
Pass `?export=csv`, `?export=xlsx`, or `?export=pdf` on GL/TB/P&L/BS/CF endpoints (requires `reports:export` permission).
