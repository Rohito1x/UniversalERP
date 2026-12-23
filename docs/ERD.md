# Entity-Relationship Diagrams (ERD)

These Mermaid diagrams document the core target schema to be implemented sequentially from Phase 2 through Phase 10. All tenant-owned entities carry `tenant_id` and participate in composite `(tenant_id, id)` foreign keys and PostgreSQL RLS policies.

## 1. Identity, Multi-Tenancy & Onboarding

```mermaid
erDiagram
    USERS ||--o{ USER_SESSIONS : holds
    USER_SESSIONS ||--o{ REFRESH_TOKENS : rotates
    USERS ||--o{ USER_MFA : configures
    USERS ||--o{ TENANT_USERS : belongs_to
    TENANTS ||--o{ TENANT_USERS : has_member
    TENANTS ||--|| BUSINESS_PROFILES : defines
    TENANTS ||--|| BUSINESS_THEMES : brands
    TENANTS ||--o{ BRANCHES : operates
    TENANTS ||--o{ BUSINESS_DOCUMENTS : uploads
    BUSINESS_DOCUMENTS ||--o{ BUSINESS_VERIFICATION_HISTORY : tracks
    BUSINESS_PROFILES }o--|| FILES : requires_logo
    BUSINESS_DOCUMENTS }o--|| FILES : stores_scan
    TENANTS ||--o{ FISCAL_YEARS : configures
```

## 2. Industry Registry, Module Engine & RBAC

```mermaid
erDiagram
    INDUSTRIES ||--o{ BUSINESS_INDUSTRIES : classifies
    TENANTS ||--o{ BUSINESS_INDUSTRIES : operates_in
    INDUSTRIES ||--o{ INDUSTRY_MODULES : recommends
    MODULES ||--o{ INDUSTRY_MODULES : mapped_to
    MODULES ||--o{ MODULE_DEPENDENCIES : requires
    MODULES ||--o{ TENANT_MODULES : activated_for
    TENANTS ||--o{ TENANT_MODULES : enables
    TENANTS ||--o{ ROLES : defines
    ROLES ||--o{ ROLE_PERMISSIONS : grants
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : assigned_in
    MODULES ||--o{ PERMISSIONS : owns
    TENANT_USERS ||--o{ USER_ROLES : receives
    ROLES ||--o{ USER_ROLES : assigned_to
    TENANT_USERS ||--o{ BRANCH_PERMISSIONS : scoped_to
    BRANCHES ||--o{ BRANCH_PERMISSIONS : restricts
```

## 3. Core ERP: CRM, Inventory, Sales & Purchases

```mermaid
erDiagram
    TENANTS ||--o{ CUSTOMERS : manages
    TENANTS ||--o{ SUPPLIERS : manages
    PRODUCT_CATEGORIES ||--o{ PRODUCTS : groups
    PRODUCT_UNITS ||--o{ PRODUCTS : measures
    PRODUCTS ||--o{ PRODUCT_VARIANTS : specializes
    WAREHOUSES ||--o{ STOCK_BALANCES : holds
    PRODUCTS ||--o{ STOCK_BALANCES : tracked_in
    PRODUCTS ||--o{ PRODUCT_BATCHES : batched_as
    STOCK_BALANCES ||--o{ STOCK_MOVEMENTS : audited_by
    CUSTOMERS ||--o{ SALES_ORDERS : places
    CUSTOMERS ||--o{ SALES : buys
    SALES ||--o{ SALE_ITEMS : contains
    PRODUCTS ||--o{ SALE_ITEMS : sold_as
    SUPPLIERS ||--o{ PURCHASE_ORDERS : receives
    SUPPLIERS ||--o{ PURCHASES : supplies
    PURCHASES ||--o{ PURCHASE_ITEMS : contains
    PRODUCTS ||--o{ PURCHASE_ITEMS : bought_as
```

## 4. Invoicing, Payments & Double-Entry Accounting

```mermaid
erDiagram
    BRANCHES ||--o{ INVOICE_SEQUENCES : numbers
    FISCAL_YEARS ||--o{ INVOICE_SEQUENCES : scopes
    SALES ||--o| INVOICES : bills
    CUSTOMERS ||--o{ INVOICES : billed_to
    INVOICES ||--o{ INVOICE_ITEMS : itemizes
    INVOICES ||--o{ INVOICE_STATUS_HISTORY : audits
    INVOICES ||--o{ CREDIT_NOTES : adjusts_down
    INVOICES ||--o{ DEBIT_NOTES : adjusts_up
    PAYMENTS ||--o{ PAYMENT_ALLOCATIONS : settles
    INVOICES ||--o{ PAYMENT_ALLOCATIONS : settled_by
    FISCAL_YEARS ||--o{ ACCOUNTING_PERIODS : divides
    ACCOUNTING_PERIODS ||--o{ JOURNAL_ENTRIES : contains
    JOURNAL_ENTRIES ||--|{ JOURNAL_LINES : balances
    ACCOUNTS ||--o{ JOURNAL_LINES : classifies
    INVOICES ||--o| JOURNAL_ENTRIES : posts
    PAYMENTS ||--o| JOURNAL_ENTRIES : posts
    BANK_ACCOUNTS ||--o{ BANK_TRANSACTIONS : logs
    BANK_TRANSACTIONS ||--o{ RECONCILIATIONS : matches
```

## 5. HR, Payroll & SaaS Subscriptions

```mermaid
erDiagram
    DEPARTMENTS ||--o{ EMPLOYEES : organizes
    DESIGNATIONS ||--o{ EMPLOYEES : titles
    EMPLOYEES ||--o{ ATTENDANCE : logs
    EMPLOYEES ||--o{ LEAVE_REQUESTS : requests
    EMPLOYEES ||--o{ SALARY_STRUCTURES : paid_by
    PAYROLL_RUNS ||--o{ PAYSLIPS : generates
    EMPLOYEES ||--o{ PAYSLIPS : receives
    PAYROLL_RUNS ||--o| JOURNAL_ENTRIES : posts
    SUBSCRIPTION_PLANS ||--o{ PLAN_MODULES : includes
    MODULES ||--o{ PLAN_MODULES : gated_by
    SUBSCRIPTION_PLANS ||--o{ SUBSCRIPTIONS : governs
    TENANTS ||--o{ SUBSCRIPTIONS : subscribes
    SUBSCRIPTIONS ||--o{ SUBSCRIPTION_PAYMENTS : billed_via
    TENANTS ||--o{ USAGE_RECORDS : metered_by
```
