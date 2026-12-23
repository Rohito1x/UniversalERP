# Chart of Accounts

Implemented via `account_groups` and `chart_of_accounts` (`backend/app/accounting/models.py`, `backend/app/accounting/service.py`).

## Categories & Normal Balances
| Category | Normal Balance | Code Range |
| --- | --- | --- |
| Asset | Debit (Contra `1510`: Credit) | `1000–1999` |
| Liability | Credit | `2000–2999` |
| Equity | Credit | `3000–3999` |
| Revenue | Credit (Contra `4020`: Debit) | `4000–4999` |
| Expense | Debit | `5000–5999` |

## Industry Templates
Call `POST /api/v1/accounting/accounts/seed-template` with `standard`, `retail`, `wholesale`, `manufacturing`, `restaurant`, or `service`.

## Protection Rules
- System accounts (`is_system = true`) cannot be deleted.
- Accounts referenced by `journal_lines` cannot be deleted (`409 ACCOUNT_IN_USE`); deactivate with `is_active = false` instead.
