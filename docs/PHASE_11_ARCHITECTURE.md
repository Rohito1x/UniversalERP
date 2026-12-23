# Phase 11 Architecture - Supply Chain Management

Phase 11 extends Phases 5/6/7/8/10 without duplicating a single table using the `scm_*` prefix:
- **Reused Phase 5:** `suppliers`, `products`, `warehouses`, `warehouse_locations`, `inventory_balances`, `inventory_movements`, `purchase_documents`, `goods_receipts`, `stock_transfers`, `next_document_number()`.
- **Reused Phase 6:** `supplier_bills`, `supplier_payments`, `export_rows_csv()`.
- **Reused Phase 7H:** `vehicles`, `drivers`.
- **Reused Phase 10:** Approval workflow patterns & audit conventions.
- **New package:** `backend/app/scm/{models,adapters,service}.py`, `backend/app/api/v1/scm.py`.
