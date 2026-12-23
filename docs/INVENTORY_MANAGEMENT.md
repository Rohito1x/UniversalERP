# Inventory Management & Immutable Movement Ledger

All stock quantity changes flow strictly through `record_stock_movement()` in `backend/app/inventory/service.py`.

## Concurrency & Integrity Guarantees

1. **Row-Locking Strategy**:
   - Acquires/creates the balance row using `INSERT INTO inventory_balances ... ON CONFLICT (tenant_id, warehouse_id, product_id, variant_id) DO NOTHING`, followed by `SELECT ... FOR UPDATE`.
   - `UNIQUE NULLS NOT DISTINCT` prevents duplicate balance rows for products without variants.
   - Tested under concurrent `ThreadPoolExecutor` workers against PostgreSQL 17 proving zero overselling or lost updates.
2. **Immutable Append-Only Ledger (`inventory_movements`)**:
   - PostgreSQL `FORCE ROW LEVEL SECURITY` enforces `FOR UPDATE USING (false)` and `FOR DELETE USING (false)` — neither application code nor tenants can rewrite or delete historical movements.
   - Corrections and sales cancellations append compensating entries (`stock_adjustment`, `customer_return`, `supplier_return`).
3. **Negative Stock Prevention**:
   - Blocked by default with `409 INSUFFICIENT_STOCK` unless `products.allow_negative_stock = true`.
4. **Separate Costing Logic**:
   - **Weighted Average (`weighted_average`)**: recalculates `inventory_balances.avg_unit_cost` on incoming stock using `compute_weighted_average_cost()` (flooring negative base qty at `0`).
   - **FIFO (`fifo`)**: pushes `inventory_cost_layers` rows on positive receipts and consumes oldest non-empty layers (`ORDER BY received_at ASC, id ASC FOR UPDATE`) on dispatches, recording exact blended unit cost on the movement and sales line snapshot.
5. **Movement Types**:
   - `opening_balance`, `purchase_receipt`, `sales_dispatch`, `customer_return`, `supplier_return`, `warehouse_transfer_out`, `warehouse_transfer_in`, `stock_adjustment`, `damaged_stock`, `reservation_hold`, `reservation_release`.
6. **Idempotency**: Optional `idempotency_key` deduplicates retried dispatches/adjustments.
