# Accounts Payable

Implemented in `backend/app/accounting/ar_ap_service.py`.

## Capabilities
- Supplier bills (`POST /api/v1/accounting/supplier-bills`) optionally post balanced GL entries (Dr Expense/Inventory + Input VAT, Cr AP `2000`).
- Aging report (`GET /api/v1/accounting/payables/aging`) merges open `supplier_bills` and unbilled Phase 5 `purchase_documents` across `current`, `1_30`, `31_60`, `61_90`, `over_90`.
- Supplier payments (`POST /api/v1/accounting/supplier-payments`) enforce strict overpayment protection unless `allow_advance = true`, support partial/multi-bill allocations, update bank/cash balances, and post Dr AP (`2000`), Cr Cash/Bank.
