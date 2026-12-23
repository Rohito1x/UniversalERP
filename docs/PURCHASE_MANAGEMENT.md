# Purchase Management & Goods Receipts (GRN)

Implemented in `backend/app/purchases/` and `/api/v1/purchases*`, paired with `/purchases` in Next.js.

## Document Types

- `purchase_requisition` (`PRQ`), `purchase_order` (`PO`), `purchase_invoice` (`PI`).
- Statuses: `draft` → `confirmed` → `partially_received` → `received` (or `cancelled`).

## Core Receiving Rule

**Creating or confirming a purchase order NEVER increases inventory.** Stock increases strictly through Goods Received Notes (`POST /api/v1/purchases/{id}/receive`, prefix `GRN`):

- Supports **partial deliveries** across multiple GRNs (`quantity_received <= quantity - received_qty`).
- Each GRN writes `goods_receipts`, `goods_receipt_items`, and `purchase_receipt` ledger movements via `record_stock_movement()` (updating weighted-average cost or pushing FIFO cost layers).
- **Purchase Returns** (`POST /api/v1/purchases/{id}/returns`, prefix `PRT`) validate `qty <= received_qty - returned_qty`, deduct stock via `supplier_return`, and reduce `balance_due`.
- **Supplier Payments** (`POST /api/v1/purchases/{id}/payments`) record outbound `party_payments` and prevent overpayments.
