# ADR-0001: Modular Monolith Architecture

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
The platform must span 27+ core domains and 10+ industry modules with strong cross-domain ACID transactions (sales, stock movements, invoice numbering, double-entry journals) and strict multi-tenant isolation.

## Decision
Start as a **modular monolith** in a single FastAPI codebase (`backend/app/<domain>/`) backed by one PostgreSQL database. Enforce clear package boundaries (routers → services → repositories, no cross-domain ORM writes).

## Consequences
- **Positive:** Single ACID transaction across sales/inventory/invoicing/accounting; unified RLS & Alembic migration graph; faster local dev and lower hosting cost.
- **Negative:** Requires discipline to avoid tight module coupling (guarded by code review and import-boundary checks in CI).
- **Extraction Path:** High-load domains (notifications, PDF rendering, external IRD/payment workers, heavy analytics) can be extracted behind their service interfaces later without rewriting core business logic.
