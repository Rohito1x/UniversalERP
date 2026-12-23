# Automated Invoice Engine (Phase 6)

Implemented in `backend/app/invoicing/models.py` and `backend/app/invoicing/service.py`.

## Capabilities
- **Invoice types:** `sales_invoice`, `tax_invoice`, `proforma_invoice` (proformas do not hit the GL).
- **Transaction-safe numbering:** `invoice_sequences` uses PostgreSQL `INSERT ... ON CONFLICT (tenant_id, prefix, fiscal_year) DO UPDATE SET last_number = invoice_sequences.last_number + 1 RETURNING last_number` — zero duplicates under concurrency.
- **Immutable snapshots:** Issuing an invoice snapshots business identity/branding/PAN/VAT (`business_snapshot`) and customer details (`customer_snapshot`). PostgreSQL trigger `trg_customer_invoices_immutable` blocks mutating snapshot totals or deleting issued invoices.
- **Corrections:** Credit notes (`/credit-notes`) and Debit notes (`/debit-notes`) adjust AR, revenue, and tax through balanced GL journals.
- **Templates & Formats:** `invoice_templates` supports `a4`, `a5`, `thermal_58`, and `thermal_80` PDF rendering via ReportLab with XML escaping.
- **Secure Sharing:** `POST /api/v1/invoices/{id}/share` returns a one-time URL-safe token and persists only its SHA-256 hash (`share_token_hash`).
