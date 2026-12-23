# Nepal Tax Configuration

> **Disclaimer:** This platform provides configurable tax calculation and reporting tools only. It does **not** claim IRD, CBMS, or government certification or approval. Administrators must verify all tax rates and statutory invoice requirements against official rules.

## Configurable Nepal Defaults
- Currency: `NPR`
- Timezone: `Asia/Kathmandu`
- Fiscal year label: configurable (default e.g. `2083/84`, BS month period labels `Shrawan` → `Ashadh`).
- Tax registration fields: `pan_number`, `vat_number` (9 numeric digits validated structurally by `NepalComplianceAdapter`), `is_vat_registered`.
- Default editable tax categories seeded on first read:
  - `VAT_STD` (configurable standard rate, default `13.0000%`, recoverable)
  - `ZERO_RATED` (`0.0000%`, recoverable)
  - `EXEMPT` (`0.0000%`, non-recoverable)

## Payment Gateway Adapters
`backend/app/payments/adapters.py` provides constant-time HMAC-SHA256 callback signature verification interfaces for eSewa, Khalti, and Fonepay. No simulated successful payments exist.
