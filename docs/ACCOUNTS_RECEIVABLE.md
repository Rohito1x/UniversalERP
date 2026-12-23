# Accounts Receivable

Implemented in `backend/app/accounting/ar_ap_service.py`.

## Capabilities
- Tracks issued/partially paid `customer_invoices` and unbilled confirmed Phase 5 `sales_documents`.
- Aging buckets: `current`, `1_30`, `31_60`, `61_90`, `over_90` via `GET /api/v1/accounting/receivables/aging`.
- Customer payments (`POST /api/v1/accounting/customer-payments`) support:
  - Partial and multi-invoice allocations via `payment_allocations`.
  - Advance credits when `allow_advance = true`.
  - Atomic `SELECT ... FOR UPDATE` row locking against race conditions.
  - Idempotency via `(tenant_id, idempotency_key)`.
  - Automated GL journal: Dr Cash/Bank, Cr Accounts Receivable (`1100`).
  - Reversal/refund via `POST /api/v1/accounting/customer-payments/{id}/reverse`.
