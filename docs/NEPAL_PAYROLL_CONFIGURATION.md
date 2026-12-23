# Nepal Payroll Configuration Guide

> **Disclaimer:** Tax slabs and statutory contribution rates (PF/SSF) are completely configurable and versioned per tenant. No IRD or SSF government approval or live filing integration is claimed.

## Configuring Tax Rules
Call `POST /api/v1/payroll/tax-rules` (or use **Payroll → Tax Rules (Nepal)** at `/payroll`):
- `country_iso`: `NP` (or any ISO-2 country code for international expansion)
- `fiscal_year`: e.g. `2083/84`
- `filing_status`: `single` or `married`
- `effective_from` / `effective_to`: historical payroll runs automatically resolve the rule version effective on `period.end_date`
- `slabs`: ordered JSON array `[{"up_to": "500000", "rate_percent": "1"}, ..., {"up_to": null, "rate_percent": "30"}]`
- `pf_employee_percent`, `pf_employer_percent`, `ssf_employee_percent`, `ssf_employer_percent`
