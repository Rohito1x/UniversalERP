# Payment Gateway Integration Design

> **Implementation Phase:** Phase 6 (ledger payments) & Phase 10 (gateway adapters) — Design Baseline.

## Provider Adapter Architecture
- Planned Nepal providers: **eSewa**, **Khalti**, **Fonepay** (where officially supported), Bank Transfer, Cash, QR.
- Future international providers: **Stripe**, **PayPal**, regional gateways.
- **Strict Separation:** SaaS **subscription payments** (tenant → platform) are modeled and reconciled separately from **business customer payments** (customer → tenant).

## Security & Reliability Rules
1. Never trust payment success reported solely by frontend redirects/callbacks — always perform server-side verification with the provider API.
2. Validate webhook signatures/HMAC headers before processing.
3. Persist `(provider, external_event_id)` uniquely in `webhook_events` for idempotent duplicate protection.
4. Store provider API keys/secrets encrypted at rest (never in Git, logs, or frontend bundles).
5. Support partial payments, allocations, refunds, failed states, and reconciliation reports.
6. No gateway integration may be marked complete until tested end-to-end using official sandbox or authorized credentials.
