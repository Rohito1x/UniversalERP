# Phase 5 API Documentation

All endpoints are mounted under `/api/v1/`, require a valid Bearer JWT with an active workspace selected (`POST /api/v1/tenants/switch`), enforce RBAC (`ROLE_ERP_PERMISSIONS`), require the corresponding module to be active in Phase 4 (`tenant_modules`), and execute inside transaction-local PostgreSQL `FORCE RLS`.

## Products & Catalog (`/api/v1/products`)
- `GET /api/v1/products` — Paginated search/filter (`search`, `product_type`, `category_id`, `status`)
- `POST /api/v1/products` — Create product/service/digital + variants + optional opening stock
- `GET /api/v1/products/{id}` · `PUT /api/v1/products/{id}` · `DELETE /api/v1/products/{id}` (archive)
- `POST /api/v1/products/{id}/variants` · `POST /api/v1/products/{id}/image`
- `GET/POST /api/v1/products/{units,categories,brands}`
- `GET /api/v1/products/export/{csv,xlsx}` · `POST /api/v1/products/import` (CSV/XLSX atomic validation)

## Inventory & Warehouses (`/api/v1/inventory`, `/api/v1/warehouses`)
- `GET /api/v1/inventory` — Stock balances (`warehouse_id`, `product_id`, `low_stock_only`)
- `GET /api/v1/inventory/movements` — Immutable ledger stream
- `POST /api/v1/inventory/adjustments` — Atomic stock addition/reduction (`opening_balance`, `stock_adjustment`, `damaged_stock`)
- `GET /api/v1/inventory/low-stock` — Low-stock & out-of-stock summary
- `GET/POST /api/v1/inventory/transfers` · `POST /api/v1/inventory/transfers/{id}/{submit,approve,dispatch,receive,cancel}`
- `GET/POST /api/v1/warehouses` · `GET/PUT /api/v1/warehouses/{id}` · `POST /api/v1/warehouses/{id}/locations`

## CRM (`/api/v1/customers`, `/api/v1/suppliers`)
- `GET/POST /api/v1/customers` · `GET/PUT /api/v1/customers/{id}` · `GET /api/v1/customers/export/csv`
- `GET/POST /api/v1/suppliers` · `GET/PUT /api/v1/suppliers/{id}`

## Sales, Quotations & Orders (`/api/v1/sales`, `/api/v1/quotations`, `/api/v1/orders`)
- `GET/POST /api/v1/sales` · `GET /api/v1/sales/{id}`
- `POST /api/v1/sales/{id}/confirm` · `POST /api/v1/sales/{id}/cancel`
- `POST /api/v1/sales/{id}/returns` · `POST /api/v1/sales/{id}/payments` · `GET /api/v1/sales/{id}/pdf`
- `GET/POST /api/v1/quotations` · `GET /api/v1/quotations/{id}` · `POST /api/v1/quotations/{id}/convert` · `GET /api/v1/quotations/{id}/pdf`
- `GET/POST /api/v1/orders` · `PUT /api/v1/orders/{id}/status`

## Purchases (`/api/v1/purchases`)
- `GET/POST /api/v1/purchases` · `GET /api/v1/purchases/{id}`
- `POST /api/v1/purchases/{id}/confirm` (no stock increase)
- `POST /api/v1/purchases/{id}/receive` (GRN partial/full receipt — increases stock)
- `POST /api/v1/purchases/{id}/returns` · `POST /api/v1/purchases/{id}/payments` · `GET /api/v1/purchases/{id}/pdf`

## Expenses (`/api/v1/expenses`)
- `GET/POST /api/v1/expenses/categories`
- `GET/POST /api/v1/expenses` · `GET/PUT /api/v1/expenses/{id}`
- `POST /api/v1/expenses/{id}/{submit,approve,reject}`
- `POST /api/v1/expenses/{id}/receipt` · `GET /api/v1/expenses/{id}/pdf`

## Dashboard (`/api/v1/dashboard`)
- `GET /api/v1/dashboard/summary` (`preset`, `date_from`, `date_to`)
- `GET /api/v1/dashboard/sales` · `purchases` · `inventory` · `expenses`
