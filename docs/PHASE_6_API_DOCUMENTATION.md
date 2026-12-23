# Phase 6 API Documentation

All endpoints are mounted under `/api/v1`, require Bearer JWT authentication, enforce tenant RLS isolation, Phase 4 module activation (`accounting`, `invoicing`, `tax_config`, `reports`), and RBAC permissions.

## Accounting (`/api/v1/accounting`) — 32 paths
- `GET/POST /account-groups`
- `GET/POST /accounts`, `POST /accounts/seed-template`, `PUT/DELETE /accounts/{account_id}`
- `GET/POST /fiscal-years`, `POST /fiscal-years/{fiscal_year_id}/close`, `POST /periods/{period_id}/{new_status}`
- `GET/POST /journals`, `GET /journals/{journal_id}`, `POST /journals/{journal_id}/post`, `POST /journals/{journal_id}/reverse`
- `GET /ledger`, `GET /trial-balance`
- `GET /receivables`, `GET /receivables/aging`, `GET/POST /customer-payments`, `POST /customer-payments/{payment_id}/reverse`
- `GET /payables`, `GET /payables/aging`, `POST /supplier-bills`, `GET/POST /supplier-payments`
- `GET/POST /bank-accounts`, `GET/POST /cash-accounts`, `GET /bank-transactions`, `POST /bank-accounts/{bank_account_id}/transactions`, `POST /bank-transfers`
- `GET/POST /bank-reconciliation`, `POST /bank-reconciliation/{reconciliation_id}/match`
- `GET/POST /asset-categories`, `GET/POST /fixed-assets`, `POST /fixed-assets/{asset_id}/depreciate`, `POST /fixed-assets/{asset_id}/dispose`

## Tax (`/api/v1/tax`) — 3 paths
- `GET/PUT /configuration`
- `GET /reports`
- `GET /resolve`

## Invoices (`/api/v1/invoices`) — 9 paths
- `GET/POST /templates`
- `GET/POST /`
- `GET /{invoice_id}`, `POST /{invoice_id}/issue`, `POST /{invoice_id}/cancel`, `POST /{invoice_id}/share`
- `POST /{invoice_id}/credit-notes`, `POST /{invoice_id}/debit-notes`
- `GET /{invoice_id}/pdf?paper_size=a4|a5|thermal_58|thermal_80`

## Reports (`/api/v1/reports`) — 6 paths
- `GET /profit-loss`, `GET /balance-sheet`, `GET /cash-flow`, `GET /general-ledger`, `GET /trial-balance` (each supports `?export=csv|xlsx|pdf`)
- `GET /inventory-valuation`
