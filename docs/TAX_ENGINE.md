# Tax Engine

Implemented in `backend/app/taxation/models.py` and `backend/app/taxation/service.py`.

## Design
- **Effective-dated rates:** `tax_rates` stores `effective_from` and nullable `effective_to` so historical invoices preserve the exact tax rate in force on their issue date.
- **No hardcoded rates across business logic:** All rates resolve via `resolve_effective_tax_rate(session, tenant_id, category_code, as_of_date)`.
- **Treatments:** `taxable`, `zero_rated`, `exempt`; supports tax-inclusive and tax-exclusive decimal calculations.
- **Append-only audit trail:** `tax_transactions` is RLS-protected with `UPDATE` and `DELETE` denied.
- **Tax Reports:** `GET /api/v1/tax/reports` aggregates output sales tax, recoverable purchase tax, recoverable expense tax, adjustments, and net VAT payable.
