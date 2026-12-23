# Database Design — Universal ERP SaaS Platform

**Primary Source of Truth:** PostgreSQL 17  
**Driver / ORM:** Psycopg 3 + SQLAlchemy 2.x  
**Migration Tool:** Alembic (strictly versioned forward/backward migrations)

---

## 1. Foundational Conventions

| Concern | Standard | Rationale |
| --- | --- | --- |
| Primary Keys | `UUID` (`id`), generated via UUIDv7 (app-side ordered) or `gen_random_uuid()` | Non-enumerable across URLs/APIs; UUIDv7 preserves B-tree locality |
| Tenant Column | `tenant_id UUID NOT NULL` on every tenant-owned table | Uniform RLS policy expression and composite key enforcement |
| Composite Tenant FKs | `UNIQUE (tenant_id, id)` on parent tables + `FOREIGN KEY (tenant_id, x_id) REFERENCES parent (tenant_id, id)` | Prevents cross-tenant relational references even if application code has a bug |
| Monetary Values | `NUMERIC(18, 4)` for amounts/totals; `NUMERIC(20, 6)` for unit prices/exchange rates | Zero floating-point rounding drift |
| Quantities | `NUMERIC(18, 6)` | Supports fractional units (kg, liters, hours, raw materials) |
| Timestamps | `TIMESTAMPTZ NOT NULL DEFAULT now()` (UTC) | Unambiguous across Nepal (`Asia/Kathmandu`, UTC+5:45) and global zones |
| Flexible Config | `JSONB NOT NULL DEFAULT '{}'::jsonb` (with Pydantic validation at app layer) | Country-specific tax fields, module feature flags, print templates |
| Case-insensitive Emails | `CITEXT` (via `citext` extension) or normalized lowercase unique index | Prevents duplicate `User@x.com` vs `user@x.com` |
| Soft Deletion | `deleted_at TIMESTAMPTZ NULL` ONLY on mutable master data (products, customers); **never** on posted journals, stock movements, issued invoices, or audit logs | Financial & regulatory immutability |

## 2. Database Role Separation

| Role | Privileges | Used By |
| --- | --- | --- |
| `postgres` | Superuser (bootstrap only) | Container initialization (`infrastructure/docker/postgres/init.sql`) |
| `erp_migrator` | Schema owner, DDL rights (`CREATE`, `ALTER`) | Alembic migration job only (never runtime app) |
| `erp_app` | `NOSUPERUSER`, `NOBYPASSRLS`, `NOCREATEDB`, `NOCREATEROLE`; DML only (`SELECT`, `INSERT`, `UPDATE`, `DELETE` — no `DELETE`/`UPDATE` on immutable tables via grants/triggers) | FastAPI & Celery runtime |
| `erp_readonly` *(Phase 13)* | Read-only analytics/backup role | Replicas / BI exports (respecting RLS or explicit audit policy) |

## 3. PostgreSQL Row-Level Security (RLS) Pattern

Applied from Phase 2 onward to every tenant-owned table:

```sql
ALTER TABLE <table_name> ENABLE ROW LEVEL SECURITY;
ALTER TABLE <table_name> FORCE ROW LEVEL SECURITY;

CREATE POLICY <table_name>_tenant_isolation ON <table_name>
    USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
```

- When `app.current_tenant_id` is unset or empty, `NULLIF(..., '')::uuid` returns `NULL`, so `tenant_id = NULL` evaluates to `UNKNOWN` (**fail-closed: zero rows visible, zero writes allowed**).
- `FORCE ROW LEVEL SECURITY` ensures even table owners cannot accidentally skip policies during non-superuser operations.
- Super Admin cross-tenant platform queries run through explicitly defined, audited platform procedures/views (never silently granting `BYPASSRLS` to the web runtime).

## 4. Phase 1 Table Created Now

| Table | Purpose |
| --- | --- |
| `system_metadata` | Minimal Phase 1 foundation table (`key`, `value`, `description`, `updated_at`) proving Alembic DDL, migration roundtrips, and DB read/write health without pre-creating incomplete Phase 2+ schemas. |

## 5. Planned Normalized Schema by Domain (Phases 2–10)

### 5.1 Authentication & Identity (Global, not tenant-owned) — Phase 2
- `users`: `id`, `email` (unique lowercase/citext), `phone` (nullable unique), `password_hash` (Argon2id), `full_name`, `status` (`active`, `pending_verification`, `suspended`, `deleted`), `email_verified_at`, `phone_verified_at`, `is_platform_admin`, `failed_login_count`, `locked_until`, `created_at`, `updated_at`.
- `user_sessions`: `id`, `user_id` FK, `device_id` FK, `ip_address` (`INET`), `user_agent`, `active_tenant_id` (nullable), `expires_at`, `revoked_at`, `last_seen_at`.
- `refresh_tokens`: `id`, `session_id` FK, `token_hash` (SHA-256 hash — raw token never stored), `family_id` (for reuse detection), `parent_token_id`, `expires_at`, `revoked_at`, `replaced_by_id`.
- `user_devices`: `id`, `user_id` FK, `device_fingerprint_hash`, `device_name`, `platform` (`web`/`android`), `push_token` (encrypted), `last_ip`, `trusted_at`.
- `user_mfa`: `id`, `user_id` FK, `method` (`totp`), `secret_encrypted`, `backup_codes_hashes` (JSONB), `enabled_at`.
- `login_history`: `id`, `user_id` (nullable for unknown email), `email_attempted_hash`, `ip_address`, `user_agent`, `outcome` (`success`/`failed`/`locked`/`mfa_required`), `reason`, `created_at`.
- `password_reset_tokens`, `email_verifications`, `phone_verifications`: hashed single-use tokens with `expires_at`, `consumed_at`, `attempt_count`.

### 5.2 Geographic & Localization (Global Reference) — Phase 3
- `countries` (ISO 3166-1 alpha-2, tax ID schema metadata), `provinces`, `districts`, `municipalities` (pre-seeded for Nepal's 7 provinces, 77 districts, 753 local levels when Phase 3 executes).
- `currencies` (ISO 4217, decimal precision, symbol), `timezones` (IANA), `languages` (BCP 47).
- `fiscal_years`: tenant-scoped (`tenant_id`, `code`, `label`, `start_date`, `end_date`, `calendar_type` `BS`/`AD`, `is_current`, `is_closed`).

### 5.3 Tenant, Business Onboarding & Branding — Phases 2–4
- `tenants`: `id`, `slug` (unique), `status` (`draft`, `pending_review`, `additional_info_required`, `active`, `suspended`, `deactivated`), `country_code`, `default_currency_code`, `timezone`, `activated_at`, `suspended_at`, `created_at`.
- `tenant_users`: `tenant_id`, `user_id`, `status` (`invited`, `active`, `suspended`), `is_owner`, `joined_at`, `UNIQUE (tenant_id, user_id)`. (RLS: users see own memberships via dedicated membership policy.)
- `business_profiles`: `tenant_id` PK/FK, `legal_name`, `trading_name`, `registration_number`, `legal_structure`, `business_type`, `tax_identifiers` (JSONB + indexed generated/explicit `pan_number`, `vat_number`), `province_id`, `district_id`, `municipality_id`, `ward_number`, `address_line`, `official_email`, `phone`, `website`, `established_on`, `logo_file_id` (required non-null before activation via CHECK/service trigger + state machine).
- `business_document_requirements`: platform-managed rules keyed by `country_code`, `industry_id`, `business_type`, `legal_structure`, `document_type`, `is_mandatory`, `effective_from`, `effective_to`.
- `business_documents`: `tenant_id`, `id`, `document_type`, `document_number`, `issuing_authority`, `issue_date`, `expiry_date`, `file_id`, `status` (`pending`, `under_review`, `approved`, `rejected`, `expired`, `additional_info_required`), `rejection_reason`, `reviewer_id`, `reviewed_at`, `replaces_document_id`.
- `business_verification_history`: append-only status transitions with actor, notes, timestamp.
- `branches`: `tenant_id`, `id`, `code`, `name`, `is_head_office`, address fields, `tax_branch_code`, `working_hours` (JSONB), `status`.
- `business_themes`: `tenant_id` PK/FK, `primary_color`, `secondary_color`, `accent_color`, `background_color`, `surface_color`, `text_color`, `sidebar_color`, `default_mode` (`light`/`dark`), `extracted_palette` (JSONB), `wcag_verified` (boolean), `updated_at`.
- `business_settings`: `tenant_id`, `key`, `value` (JSONB).

### 5.4 Industry & Module Registry — Phase 4
- `industries` (global): `id`, `slug`, `name`, `description`, `icon`, `is_active`.
- `business_industries` (tenant): `tenant_id`, `industry_id`, `is_primary`.
- `modules` (global): `id`, `slug`, `name`, `version`, `category` (`core`/`industry`), `description`, `is_billable`, `is_active`.
- `module_versions` (global): immutable version history and compatibility metadata.
- `industry_modules` (global): `industry_id`, `module_id`, `auto_activate` (boolean).
- `module_dependencies` (global): `module_id`, `depends_on_module_id`, `CHECK (module_id <> depends_on_module_id)` + DAG cycle check on write.
- `tenant_modules`: `tenant_id`, `module_id`, `status` (`active`, `disabled`, `pending_migration`), `activated_at`, `deactivated_at`, `activated_by`. Never drops historical data on deactivation.
- `module_configurations`: `tenant_id`, `module_id`, `config` (JSONB).

### 5.5 Access Management (RBAC) — Phases 2 & 4
- `permissions` (global): `id`, `code` (e.g., `invoices.create`, `accounting.journal.post`), `module_id`, `description`.
- `roles`: `tenant_id` (nullable for platform templates / non-null for tenant roles), `id`, `slug`, `name`, `is_system`, `is_active`.
- `role_permissions`: `role_id`, `permission_id`.
- `user_roles`: `tenant_id`, `user_id`, `role_id`.
- `branch_permissions`: `tenant_id`, `user_id`, `branch_id`, `scope` (`all`/`restricted`).

### 5.6 CRM — Phase 5
- `customers`, `customer_addresses`, `suppliers`, `supplier_addresses`, `customer_transactions` (ledger mirror linked to AR/payments). All tenant-owned with composite FKs.

### 5.7 Products & Inventory — Phase 5
- `product_categories`, `product_units`, `products`, `product_variants`, `warehouses`.
- `product_batches` (batch code, expiry date, manufacturing date), `serial_numbers`.
- `stock_balances`: `(tenant_id, warehouse_id, product_id, variant_id, batch_id)` unique key, `quantity_on_hand NUMERIC(18,6)`, `quantity_reserved`, `avg_unit_cost NUMERIC(20,6)`, `version` (optimistic locking).
- `stock_movements`: **append-only** ledger (`movement_type`, `quantity_delta`, `unit_cost`, `reference_type`, `reference_id`, `created_by`, `created_at`). DB rule/trigger prevents direct `stock_balances` mutations without corresponding movement creation inside service transactions.
- `stock_transfers`, `stock_transfer_items`, `stock_adjustments`, `stock_adjustment_items`.

### 5.8 Sales & Purchases — Phase 5
- `quotations`, `quotation_items`, `sales_orders`, `sales_order_items`, `sales`, `sale_items`, `sales_returns`, `sales_return_items`.
- `purchase_orders`, `purchase_order_items`, `purchases`, `purchase_items`, `purchase_returns`, `purchase_return_items`.

### 5.9 Invoicing, Tax & Payments — Phases 6 & 10
- `tax_rules`: `country_code`, `tenant_id` (nullable for statutory default), `code`, `name`, `rate NUMERIC(8,4)`, `tax_type` (`vat`, `sales_tax`, `excise`, `exempt`, `zero_rated`), `effective_from`, `effective_to`, `metadata` (JSONB).
- `invoice_sequences`: `tenant_id`, `branch_id`, `fiscal_year_id`, `document_type` (`invoice`, `credit_note`, `debit_note`), `prefix`, `current_value BIGINT`, `padding`. Updated strictly via `SELECT ... FOR UPDATE` inside the issuance transaction.
- `invoices`: `tenant_id`, `id`, `branch_id`, `fiscal_year_id`, `invoice_number`, `document_type`, `status` (`draft`, `issued`, `partially_paid`, `paid`, `cancelled`), `issued_at`, `seller_snapshot` (JSONB — immutable legal name, logo key, PAN/VAT, address at issuance), `customer_snapshot` (JSONB), `currency_code`, `exchange_rate`, `subtotal`, `discount_total`, `taxable_total`, `non_taxable_total`, `tax_total`, `grand_total`, `paid_total`, `balance_due`, `qr_payload`, `pdf_file_id`, `reprint_count`, `posted_journal_id`. Unique `(tenant_id, fiscal_year_id, branch_id, document_type, invoice_number)`.
- `invoice_items`, `invoice_status_history`, `credit_notes`, `debit_notes`, `refunds`.
- `payments`, `payment_allocations`.

### 5.10 Double-Entry Accounting — Phase 6
- `accounts`: `tenant_id`, `id`, `code`, `name`, `account_type` (`asset`, `liability`, `equity`, `revenue`, `expense`), `parent_id`, `is_group`, `is_system`, `currency_code`, `is_active`.
- `accounting_periods`: `tenant_id`, `fiscal_year_id`, `name`, `start_date`, `end_date`, `status` (`open`, `locked`, `closed`).
- `journal_entries`: `tenant_id`, `id`, `period_id`, `entry_number`, `entry_date`, `source_type`, `source_id`, `status` (`draft`, `posted`, `reversed`), `reversal_of_id`, `posted_at`, `posted_by`, `total_debit`, `total_credit`, `CHECK (total_debit = total_credit)`.
- `journal_lines`: `tenant_id`, `id`, `journal_entry_id`, `account_id`, `branch_id`, `debit NUMERIC(18,4) >= 0`, `credit NUMERIC(18,4) >= 0`, `CHECK ((debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0))`.
- **Immutability trigger (Phase 6):** PostgreSQL `BEFORE UPDATE OR DELETE` trigger rejects modifications/deletions on `journal_entries` where `status = 'posted'` (except setting `reversed_by_id`) and on any `journal_lines` belonging to a posted entry; `CONSTRAINT TRIGGER DEFERRABLE INITIALLY DEFERRED` verifies `SUM(debit) = SUM(credit)` and `> 0` before any entry can commit as `posted`.
- `bank_accounts`, `bank_transactions`, `reconciliations`.

### 5.11 HR & Payroll — Phase 8
- `departments`, `designations`, `shifts`, `holidays`, `employees`, `employee_documents`, `attendance`, `leave_requests`.
- `salary_structures`, `salary_components`, `payroll_runs`, `payslips`, `payslip_items`.

### 5.12 SaaS Subscriptions — Phase 9 (Platform-owned, kept separate from tenant sales/payments)
- `subscription_plans`, `plan_modules`, `subscriptions`, `subscription_payments`, `usage_records`.

### 5.13 Platform, Files, Integrations & Audit — Phases 2–10
- `files`: `id`, `tenant_id` (nullable only for platform assets), `object_key`, `original_filename`, `mime_type`, `size_bytes`, `sha256_hex`, `scan_status` (`pending`, `clean`, `infected`, `failed`), `uploaded_by`, `created_at`.
- `notifications`, `notification_preferences`, `notification_deliveries`.
- `audit_logs`: **append-only** (range-partitioned monthly by `created_at` when volume grows), recording `tenant_id`, `actor_user_id`, `impersonation_session_id` (nullable), `action`, `resource_type`, `resource_id`, `before_state` (redacted JSONB), `after_state` (redacted JSONB), `ip_address`, `request_id`.
- `integration_connections` (credentials encrypted at rest via envelope/KMS key), `integration_logs`, `webhook_events` (unique `(provider, external_event_id)` for idempotency), `support_tickets`, `system_settings`.

### 5.14 Industry-Specific Module Tables (Phase 7)
Each industry module receives its own normalized, prefixed table family (e.g., `rest_tables`, `rest_orders`, `rest_kots`, `edu_students`, `edu_admissions`, `edu_fee_invoices`, `hc_patients`, `hc_consultations`, `mfg_boms`, `mfg_work_orders`, etc.) — **never** a single generic EAV catch-all table. Healthcare tables enforce stricter field-level/role permissions and read-access audit logs.

## 6. Indexing Strategy

- Every tenant-owned table begins composite B-tree indexes with `tenant_id` (e.g., `(tenant_id, created_at DESC)`, `(tenant_id, status)`).
- Unique business keys scoped per tenant: `(tenant_id, sku)`, `(tenant_id, code)`, `(tenant_id, fiscal_year_id, branch_id, invoice_number)`.
- Foreign keys always indexed explicitly (PostgreSQL does not auto-index referencing FK columns).
- Partial indexes for hot operational queues: `WHERE status IN ('pending', 'under_review')`, `WHERE deleted_at IS NULL`.
- GIN indexes only on queried `JSONB` columns (e.g., `business_profiles.tax_identifiers`).
