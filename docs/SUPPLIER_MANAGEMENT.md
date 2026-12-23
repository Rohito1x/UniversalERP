# Supplier Management

Implemented in `backend/app/crm/` and `/api/v1/suppliers*`, paired with `/suppliers` in Next.js.

## Features

- Auto-generated tenant-scoped supplier codes (`SUP-{FY}-{SEQ}`).
- Captures business name, contact person, email, phone, address, country, PAN/VAT `tax_identifier`, `payment_terms_days`, `opening_balance`, notes, and status (`active`/`inactive`/`blocked`).
- **Live Outstanding Payable**: computed dynamically as `opening_balance + SUM(purchase_documents.balance_due)` for active purchase documents.
- Search across business name, code, phone, and PAN/VAT.
- Integrated with purchase workflows, goods receipts, purchase returns, and `party_payments` disbursement history.
