# Phase 11 Security & Deployment Guide

## Security Controls
- All 31 Phase 11 tables enforce `ENABLE + FORCE ROW LEVEL SECURITY` under `erp_app`.
- Append-only RLS (`UPDATE`/`DELETE` denied) protects `scm_audit_logs`, `scm_stock_transfer_events`, and `scm_shipment_events`.
- Supplier banking details (`bank_name`, `bank_account_no`) require `scm:banking_read` (hidden from `member` and `viewer`).
- Supplier portal enforces active `scm_supplier_portal_accounts` binding (`403` when unlinked; never leaks internal ERP data).
- 3PL tracking uses `UnconfiguredLogisticsAdapter` returning `provider_unconfigured` — no fake real-time tracking claimed.

## Deployment
1. `alembic upgrade head` (`0011_supply_chain_procurement`)
2. `docker compose build backend frontend; docker compose up -d`
3. Verify `GET /api/v1/health/ready`, `/scm`, and `/supplier-portal`.
