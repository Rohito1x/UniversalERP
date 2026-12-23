# Product & Service Management

Implemented in `backend/app/inventory/` (`models.py`, `schemas.py`, `service.py`) and `backend/app/api/v1/products.py`, paired with `/products` in Next.js.

## Capabilities

- Supports **physical**, **service**, and **digital** items (`track_inventory` automatically forced `false` for services/digital products).
- Tenant-scoped unique SKUs (`uq_products_tenant_sku` and `uq_prod_variants_tenant_sku`).
- Product **variants** with independent SKU, barcode, attributes JSONB (size, color, model), and price overrides.
- Reusable **categories** (hierarchical `parent_id`), **brands**, and **units of measure** (`allow_decimal`).
- Configurable **tax category**, **tax rate** (`Numeric(7,4)`), **tax-inclusive** toggle, **costing method** (`weighted_average` or `fifo`), **min/max stock thresholds**, and optional `allow_negative_stock` override.
- Optional **opening stock** on creation posts an `opening_balance` entry through `record_stock_movement()`.
- Secure **product image** uploads stored in private S3 storage reusing Phase 3 magic-byte, bomb-cap, and EXIF-strip sanitization.
- **Bulk Import & Export:**
  - `GET /api/v1/products/export/csv` and `GET /api/v1/products/export/xlsx` (using `openpyxl`).
  - `POST /api/v1/products/import` validates every row (required fields, duplicate SKU against file and DB, valid types, strict decimal conversion) before committing atomically.
- Soft-delete via `status = 'archived'` preserves referential integrity with historical sales, purchases, and stock movements.
