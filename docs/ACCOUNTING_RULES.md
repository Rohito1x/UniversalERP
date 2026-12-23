# Double-Entry Accounting Rules

> **Implementation Phase:** Phase 6 — Design Baseline.

1. **Strict Double-Entry:** Every posted `journal_entry` requires at least two lines and `SUM(debit) = SUM(credit) > 0`, verified both in application services and by a PostgreSQL `DEFERRABLE INITIALLY DEFERRED` constraint trigger.
2. **Line Polarity:** Each `journal_line` carries either a positive `debit` (`credit = 0`) OR a positive `credit` (`debit = 0`), never both and never negative.
3. **Decimal Precision:** `NUMERIC(18, 4)` in DB, `Decimal` in Python, string decimals in JSON responses.
4. **Immutability:** Once `status = 'posted'`, journal headers (except linking `reversed_by_id`) and lines cannot be modified or deleted. Errors are corrected strictly by posting a linked reversal entry (`reversal_of_id`) and, where needed, a replacement entry.
5. **Period Locking:** Posting into `locked` or `closed` accounting periods is rejected by the service layer and DB validation.
6. **Reconciliation:** Trial Balance, Profit & Loss, Balance Sheet, Cash Flow, AR, and AP reports are computed directly from posted `journal_lines` — never from disconnected cached summary tables.
