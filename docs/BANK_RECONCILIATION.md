# Bank Reconciliation

Implemented in `backend/app/accounting/banking_service.py`.

## Features
- Multiple `bank_accounts` and `cash_accounts` linked to GL accounts (`1010`/`1000`).
- Deposits, withdrawals (optional contra GL posting), and deadlock-free inter-bank transfers (row locks acquired in sorted UUID order).
- CSV bank statement import (`date,description,reference,amount`) inside `POST /api/v1/accounting/bank-reconciliation`.
- Automatic matching against unreconciled `bank_transactions` by exact `Decimal` amount and reference.
- Manual matching and reconciliation via `POST /api/v1/accounting/bank-reconciliation/{id}/match`.
- No fabricated direct bank APIs are included.
