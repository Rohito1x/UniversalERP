# Restaurant & Cafe ERP (Sub-phase 7B)

Implemented in `backend/app/industries/restaurant/`, router `/api/v1/restaurant/*`, WebSocket `/api/v1/restaurant/ws/kds`, frontend `/restaurant`.

## Capabilities
- Floors, tables (`available`/`occupied`/`reserved`/`cleaning`), reservations, menu categories/items, kitchen stations, and recipes/ingredients.
- Dine-in, takeaway, and delivery orders (`restaurant_orders`, `restaurant_order_items`) with append-only `kitchen_order_status_history`.
- **Real-time Kitchen Display System (KDS):** Tenant-isolated WebSocket hub (`KdsConnectionManager`) authenticating JWT + active tenant + `restaurant:kitchen` permission.
- **Idempotent Ingredient Deduction:** Order transitions to `preparing`/`ready`/`served` (or billing) consume recipe ingredients strictly once per order (`ingredients_deducted` flag + per-line idempotency key in `inventory_movements`).
- **Billing:** Split bill calculations, configurable service charge, tax, and Phase 6 GL posting.
