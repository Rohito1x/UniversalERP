# Accounting Engine — Phase 6

The centralized double-entry accounting engine lives in `backend/app/accounting/`.

## Principles
- **Strict Decimal arithmetic:** All monetary columns use PostgreSQL `NUMERIC(19,4)` and Python `Decimal` (`app/core/money.py`). Binary `float` inputs are rejected.
- **Double-entry enforcement:** Every posted journal entry satisfies `SUM(debit) == SUM(credit) > 0`, enforced both in application services and at the database layer via `ck_journal_posted_balanced`.
- **Immutability:** PostgreSQL triggers (`trg_journal_entries_immutable`, `trg_journal_lines_immutable`) reject UPDATE/DELETE on posted or reversed journal entries and lines. Corrections require reversal entries (`POST /api/v1/accounting/journals/{id}/reverse`).
- **Tenant Isolation:** All 29 Phase 6 tables carry `tenant_id` with `ENABLE + FORCE ROW LEVEL SECURITY` using `app_current_tenant_id()`. `accounting_audit_logs` and `tax_transactions` are strictly append-only.
- **Idempotency & Outbox:** Unique `(tenant_id, idempotency_key)` constraints prevent duplicate operational postings. Posting emits `OutboxEvent` records processed by Celery (`app.workers.tasks.accounting.process_accounting_outbox_event`).

## Automated Phase 5 Hooks
- Sales confirmation (`sales_invoice`): Dr Cash/Bank & AR, Cr Sales Revenue & Output VAT; Dr COGS, Cr Inventory (when `track_inventory` is true).
- Sales return: Dr Sales Returns & Output VAT, Cr AR.
- Purchase GRN receipt: Dr Inventory, Cr Accounts Payable.
- Purchase return: Dr Accounts Payable, Cr Inventory.
- Expense approval: Dr Operating Expenses & Recoverable Tax, Cr Cash/Bank/AP.
