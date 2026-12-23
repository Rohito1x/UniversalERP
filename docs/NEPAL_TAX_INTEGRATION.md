# Nepal Tax & Compliance Integration Design

> **Implementation Phase:** Phase 6 (tax rule engine) & Phase 10 (Nepal compliance/IRD adapter) — Design Baseline.

> **Important Compliance Notice:** This platform does **not** claim official Nepal IRD approval, CBMS certification, or live government API integration until the official authorization process, credentials, and end-to-end verification have been completed. No fictional government endpoints or credentials are included anywhere in this repository.

## Configurable Nepal Adapter Scope
- Currency: `NPR`, Timezone: `Asia/Kathmandu` (UTC+5:45), Fiscal Year metadata supporting Bikram Sambat (BS) fiscal year labels alongside Gregorian (AD) `TIMESTAMPTZ` / `DATE` boundaries.
- Tax Identifiers: Configurable validation for PAN and VAT registration numbers (optional where a business is not VAT-registered).
- Effective-Dated Tax Rules: All tax percentages (taxable, exempt, zero-rated, VAT, excise) live in `tax_rules` with `effective_from` / `effective_to` dates — never hardcoded constants.
- Registers & Reports: Sales register, purchase register, credit/debit note tracking, taxable vs. non-taxable breakdowns.
- Future Authorized IRD/CBMS Sync Layer: Encrypted per-tenant credential vault, outbound request/response audit logs, exponential retry queue, idempotent duplicate prevention, reconciliation job, and admin failure alerts.
