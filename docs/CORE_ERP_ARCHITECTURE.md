# Core ERP Architecture (Phase 5)

Phase 5 delivers the shared operational ERP domains inside the existing modular monolith (`backend/app/`) without introducing separate microservices or altering Phases 1–4 infrastructure.

## Domain Map

| Domain Package | Responsibility | Phase 4 Module Gate |
| --- | --- | --- |
| `app/inventory/` | Products, services, variants, categories, brands, units, warehouses, locations, immutable stock ledger, FIFO/WAC costing, transfers | `products`, `inventory`, `warehouses` |
| `app/crm/` | Customers, customer addresses, duplicate warnings, suppliers, operational payment receipts (`party_payments`) | `customers`, `suppliers` |
| `app/sales/` | Quotations, quotation→order conversion, orders, sales invoices/proforma/delivery notes, credit limits, cancellations, returns | `sales`, `quotations`, `orders` |
| `app/purchases/` | Requisitions, purchase orders, GRN partial receipts, purchase returns, supplier payments | `purchases` |
| `app/expenses/` | Expense categories, draft/submit/approve/reject expenses, private receipt attachments | `expenses` |
| `app/dashboard/` | Real-time KPI aggregations & chart analytics driven strictly by PostgreSQL records | `dashboard` |

## Shared Core Primitives

- **`app/core/money.py`** — Strict `Decimal` arithmetic (`Numeric(19, 4)`, `ROUND_HALF_UP`), rejects floats, computes tax-exclusive and tax-inclusive totals and weighted-average costing.
- **`app/core/sequences.py`** — Concurrency-safe `INSERT ... ON CONFLICT DO UPDATE` sequential document numbering per `(tenant_id, doc_type, fiscal_year)`.
- **`app/core/erp_deps.py`** — `authorize_module_and_permission()` binds transaction-local RLS context, checks RBAC permission matrix (`owner`/`admin`/`manager`/`member`/`viewer`), and verifies the module is active in Phase 4's `tenant_modules`.
- **`app/core/pdf_engine.py`** — Pure-Python ReportLab A4 PDF engine rendering branded snapshots using the tenant's private logo and Phase 4 theme colors.

## Phase Boundary

Double-entry general ledger posting, Chart of Accounts, Trial Balance, P&L, Balance Sheet, Cash Flow, and bank reconciliation are explicitly deferred to **Phase 6**.
