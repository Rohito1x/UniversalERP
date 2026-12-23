# Sales Management

Implemented in `backend/app/sales/` and `/api/v1/sales*`, paired with `/sales` in Next.js.

## Document Types & Lifecycle

- Types: `sales_order`, `proforma_invoice`, `sales_invoice`, `delivery_note`.
- Statuses: `draft` → `confirmed` / `partially_paid` / `paid` → `cancelled`.
- Sequential atomic numbering (`SAL`, `SO`, `PRO`, `DN` + fiscal year + 5-digit sequence).
- Optional `idempotency_key` deduplicates retried creation requests.

## Financial & Inventory Guarantees

- **Strict Decimal Arithmetic**: server recomputes every line via `calculate_line()` supporting both tax-exclusive and tax-inclusive pricing (`Numeric(19, 4)`). Never trusts client totals.
- **Credit Limit Guard**: credit sales exceeding `customers.credit_limit` (when > 0) abort with `409 CREDIT_LIMIT_EXCEEDED`.
- **Immutable Transaction Snapshots**: stores `product_name_snapshot`, `sku_snapshot`, `unit_price`, `unit_cost_snapshot`, `tax_rate`, `tax_amount`, and `line_total` plus an immutable JSONB row in `business_document_snapshots`. Changing a product's current price never alters historical sales.
- **Stock Dispatch on Confirmation**: stock-tracked items call `record_stock_movement(..., movement_type="sales_dispatch", quantity_delta=-qty)` under row locks.
- **Cancellation Reversal**: cancelling a confirmed sale posts compensating `customer_return` movements for unreturned quantities without deleting historical movements.
- **Sales Returns**: validates `qty <= quantity - returned_qty`, restores stock via `customer_return`, and reduces `balance_due`.
- **Partial Payments**: recorded in `party_payments` (`direction = 'inbound'`), preventing overpayments.
