# ADR-0005: Country Compliance Adapter Pattern (Nepal First)

- **Status:** Accepted
- **Date:** 2026-12-22

## Context
Nepal is the initial target market (NPR, BS/AD fiscal year, PAN/VAT, local administrative divisions, future authorized IRD/CBMS sync), with future expansion to other countries.

## Decision
Keep all country-specific tax IDs, rates, effective dates, fiscal calendars, invoice legal fields, and government integration logic behind a pluggable **`TaxationAdapter` / compliance adapter** interface rather than hardcoding Nepal assumptions or fixed tax percentages into core ERP modules. Never invent government endpoints or claim official certification prior to completion.

## Consequences
- **Positive:** Clean global expansion; historical tax rates preserved via effective dates; zero fake regulatory claims.
- **Negative:** Slight initial abstraction overhead when implementing Phase 6/10 taxation modules.
