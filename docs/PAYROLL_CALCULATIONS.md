# Payroll Calculations & GL Integration (Phase 8D)

All calculations run strictly in Python `Decimal` (`app/payroll/service.py`).

## Formulas
- **PF Employee / Employer:** `basic_salary * (pf_percent / 100)`
- **SSF Employee / Employer:** `basic_salary * (ssf_percent / 100)`
- **Annual Taxable:** `max(0, (gross - pf_employee - ssf_employee) * 12)`
- **Monthly Tax (TDS):** Progressive slab tax on `annual_taxable` divided by `12`.
- **Total Deductions:** `monthly_tax + pf_employee + ssf_employee + loan_deduction + advance_deduction`
- **Net Salary:** `max(0, gross - total_deductions)`

## Accounting Journal on Finalization
- **Debit** `5200` Salaries & Wages = `total_gross + total_employer_contrib`
- **Credit** `2100` Tax Payable = `total_tax`
- **Credit** `2300` Accrued Expenses / Salaries & Statutory Payable = `total_net + total_statutory + total_recoveries`

Duplicate non-reversed runs for the same `payroll_period` are blocked (`409 DUPLICATE_PAYROLL_RUN`). Reversals call Phase 6 `reverse_journal_entry()` and reopen the period.
