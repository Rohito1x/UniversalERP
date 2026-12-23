# Double-Entry Accounting

Every financial event creates a `JournalEntry` header and at least two `JournalLine` rows.

## Line Rules
- `debit >= 0` and `credit >= 0` (`ck_jline_non_negative`).
- Single-sided only: `NOT (debit > 0 AND credit > 0)` (`ck_jline_single_side`).
- Non-zero line: `debit > 0 OR credit > 0` (`ck_jline_non_zero`).
- Inactive accounts are rejected.

## Posting & Reversal Lifecycle
1. **Draft (`draft`):** Editable only before posting.
2. **Posted (`posted`):** Balanced (`total_debit = total_credit > 0`), assigned to an open `accounting_period`, materialized into `account_balances`, audited in `accounting_audit_logs`, and locked by PostgreSQL triggers.
3. **Reversed (`reversed`):** Original entry stays intact with `reversed_by_id`; a new offsetting journal swaps debit and credit and links `reversal_of_id`.
