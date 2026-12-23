# Retail & Wholesale ERP (Sub-phase 7A)

Implemented in `backend/app/industries/retail/`, router `/api/v1/retail/*`, frontend `/retail`.

## Capabilities
- Multi-outlet management (`retail_outlets`) mapped to Phase 5 warehouses.
- POS terminals & cashier shifts (`pos_terminals`, `pos_sessions`) with opening cash, expected cash, closing cash, and variance reconciliation.
- Keyboard/scanner-ready barcode/SKU lookup (`GET /api/v1/retail/barcode-lookup?q=...`).
- Atomic POS checkout (`POST /api/v1/retail/pos/checkout`) reusing shared `customers` (auto-creating `WALK-IN`), `products`, `record_stock_movement`, `SalesDocument`, and `post_sale_journal` with idempotency keys.
- Wholesale tiered price lists (`retail_price_lists`, `retail_price_list_items`) and dealer/distributor accounts (`retail_dealers`).
