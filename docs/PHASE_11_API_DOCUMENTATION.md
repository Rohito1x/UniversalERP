# Phase 11 API Documentation

- **SCM (`/api/v1/scm/*`):** `GET /dashboard`, `GET/PUT /suppliers/{id}/profile`, `GET/POST /supplier-reviews`, `GET/POST /requisitions`, `GET/POST /rfqs`, `POST /rfqs/quotations`, `GET /rfqs/{id}/compare`, `GET/POST /qc`, `POST /zones`, `POST /replenishment-rules`, `GET /replenishment/recommendations`, `GET/POST /batches`, `POST /serials`, `POST /counts`, `POST /landed-costs`, `GET/POST /shipments`, `GET/POST /three-way-match`, `GET /reports/requisitions-export`
- **Supplier Portal (`/api/v1/supplier-portal/*`):** `GET /purchase-orders` (strictly scoped to `scm_supplier_portal_accounts.portal_user_id`).

Supplier banking fields (`bank_name`, `bank_account_no`) are redacted unless the caller holds `scm:banking_read`.
