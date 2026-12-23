# ADR-0004: Decimal-Safe Immutable Double-Entry Ledger

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
This is an enterprise financial ERP, not a simple income/expense tracker. Floating-point rounding errors or silently mutable financial entries break auditability and statutory compliance.

## Decision
Store all monetary values in PostgreSQL `NUMERIC(18, 4)` (prices/rates `NUMERIC(20, 6)`, quantities `NUMERIC(18, 6)`) and manipulate them exclusively via Python `Decimal` (serialized as strings in JSON APIs). Enforce balanced `SUM(debit) = SUM(credit)` and immutability of posted journals and stock movements using database constraints and triggers; corrections use explicit reversals/credit/debit notes.

## Consequences
- **Positive:** Exact penny/paisa precision; complete audit trail; reconcilable GL/TB/P&L/BS/CF statements.
- **Negative:** Slightly more explicit JSON parsing on frontend/mobile clients and stricter reversal workflows for user errors.
