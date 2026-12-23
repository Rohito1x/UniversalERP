# Phase 13 SaaS Platform Administration & Billing Architecture

Strictly separates platform administration from tenant ERP RBAC/data:
- `backend/app/subscriptions/` — Configurable plans, entitlements, trials, billing cycles, separate `subscription_invoices`, idempotent payments, HMAC-SHA256 webhook verification (`payment_adapters.py`), refunds (never auto-completed before provider confirmation), idempotent usage tracking/quotas, tenant lifecycle retention/deletion requests, and white-label custom domains pending DNS+TLS verification.
- `backend/app/admin/` — Super-Admin Control Center (`require_platform_admin` + `set_user_context()`), MRR/ARR revenue analytics (excluding failed/pending payments), tenant suspension/reactivation (never deletes data), feature flags, announcements, platform support tickets, SHA-256 hashed API keys (shown ONCE), webhooks, and append-only `platform_admin_audit_logs`.
- **Database RLS (`0013_saas_admin_subscriptions`):** 31 tables with `ENABLE + FORCE ROW LEVEL SECURITY`; 11 platform-only tables strictly require `app_is_platform_admin()` so ordinary tenant users see `0` rows even at the DB layer.
