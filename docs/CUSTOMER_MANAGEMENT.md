# Customer Management (CRM Foundation)

Implemented in `backend/app/crm/` and `/api/v1/customers*`, paired with `/customers` in Next.js.

## Features

- Supports **individual** and **business** customers with auto-generated sequential codes (`CUS-{FY}-{SEQ}`).
- Structured contact, Nepal/global geo fields, PAN/VAT `tax_identifier`, `credit_limit`, `payment_terms_days`, `opening_balance`, and nested billing/shipping `customer_addresses`.
- **Duplicate Detection (Non-Destructive)**: checks matching phone/email within the tenant and returns `duplicate_warnings` without automatically merging records.
- **Live Outstanding Balance**: computed dynamically as `opening_balance + SUM(sales_documents.balance_due)` for confirmed/partially-paid documents.
- **Credit Limit Enforcement**: confirming a credit sale checks projected receivables against `credit_limit` (when `> 0`) and returns `409 CREDIT_LIMIT_EXCEEDED`.
- Search across name, code, phone, email, and PAN/VAT, plus CSV export (`GET /api/v1/customers/export/csv`).
