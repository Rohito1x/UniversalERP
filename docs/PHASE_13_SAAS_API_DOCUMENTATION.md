# Phase 13 SaaS, Billing & Super-Admin API Documentation

## Super Admin Control Center (`/api/v1/super-admin/*`)
Protected by `require_platform_admin` + `set_user_context()` (`app_is_platform_admin()` RLS):
- `GET /dashboard` — MRR, ARR, collected revenue, outstanding invoices, failed payments, tenant counts
- `GET /tenants`, `POST /tenants/{id}/suspend`, `POST /tenants/{id}/activate`, `POST /tenants/{id}/deletion-request`
- `GET/POST /plans`
- `GET/PUT /feature-flags`, `PUT /settings`, `GET/POST /announcements`
- `GET/POST /api-keys` (returns plaintext ONCE, stores SHA-256 hash only)
- `GET /support-tickets`, `GET /audit-logs`

## Tenant Subscriptions (`/api/v1/subscriptions/*`)
- `GET /plans`, `GET /current`, `POST /subscribe`, `POST /cancel`, `GET /invoices`, `GET /usage`, `GET/POST /custom-domains`

## Payment Webhooks (`/api/v1/payment-webhooks/{provider}`)
Supports adapter shells for `esewa`, `khalti`, `connectips`, `fonepay`, `stripe`, `paypal`. Fails closed with `provider_unconfigured` until verified webhook secrets are configured; enforces idempotency (`provider + external_event_id`) and constant-time HMAC-SHA256 validation.
