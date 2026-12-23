# Quotation & Order Management

Implemented in `backend/app/sales/` and exposed under `/api/v1/quotations*` and `/api/v1/orders*`, keeping quotations, orders, and sales documents cleanly separated.

## Quotations

- Sequential numbering (`QTN-{FY}-{SEQ}`), validity date (`valid_until`), tax-inclusive/exclusive pricing, discounts, notes, and branded A4 PDF snapshot (`GET /api/v1/quotations/{id}/pdf`).
- Statuses: `draft`, `sent`, `viewed`, `accepted`, `rejected`, `expired`, `converted`.
- **Idempotent Conversion** (`POST /api/v1/quotations/{id}/convert`): locks quotation row (`FOR UPDATE`), creates a confirmed `Order` copying all item snapshots, links `converted_order_id`, and rejects conversion of `rejected`/`expired` quotations.

## Orders

- Sequential numbering (`ORD-{FY}-{SEQ}`), optional `quotation_id` and `warehouse_id` links.
- Status transitions via `PUT /api/v1/orders/{id}/status`: `draft`, `confirmed`, `processing`, `fulfilled`, `cancelled`.
- Pending order counts feed the real-time dashboard (`draft`, `confirmed`, `processing`).
