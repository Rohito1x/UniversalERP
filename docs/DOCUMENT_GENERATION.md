# Business Document Generation & Snapshots

Implemented in `backend/app/core/pdf_engine.py` (ReportLab) and `backend/app/core/documents_models.py` (`business_document_snapshots`).

## Snapshot Architecture

Whenever a quotation, sales document, purchase document, or expense is issued/confirmed, `build_business_header_snapshot()` captures a frozen point-in-time JSONB payload containing:

- Business identity (`legal_name`, `trading_name`, address, phone, email, PAN/VAT, currency, fiscal year)
- Active Phase 4 branding colors (`primary_color`, `secondary_color`) and `logo_id`
- Counterparty details (`Bill To`, `Supplier`, `Vendor / Payee`)
- Frozen line items (`name`, `sku`, `quantity`, `unit_price`, `discount_amount`, `tax_amount`, `line_total`)
- Totals (`subtotal`, `discount_total`, `tax_total`, `grand_total`, optional `paid_amount`/`balance_due`)
- Notes & terms

`business_document_snapshots` is protected by append-only PostgreSQL `FORCE RLS` (`FOR UPDATE USING (false)`, `FOR DELETE USING (false)`).

## Rendering

- Pure-Python ReportLab A4 PDF output (zero native GTK/Cairo runtime requirements).
- XML-escapes every user-supplied string (`html.escape`) prior to ReportLab `Paragraph()` rendering.
- Embeds private tenant logo bytes safely via `assert_key_belongs_to_tenant()`.
- Includes explicit disclaimer stating generated PDFs are operational snapshots and **not** government-certified or IRD-approved tax invoices.
