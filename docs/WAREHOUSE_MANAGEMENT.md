# Warehouse Management & Stock Transfers

Implemented in `backend/app/inventory/service.py` and `backend/app/api/v1/inventory.py` (`/api/v1/warehouses*` & `/api/v1/inventory/transfers*`).

## Features

- Multi-warehouse support with unique tenant-scoped `code`, default warehouse promotion, activation/deactivation, and nested `warehouse_locations` (aisle/rack/bin).
- **Transfer Workflow**:
  1. `draft` — created with source ≠ destination check (`CHECK (source_warehouse_id <> destination_warehouse_id)`).
  2. `submitted` — optional review step.
  3. `approved` — authorized by manager/admin.
  4. `dispatched` — deducts stock from **source warehouse ONLY** via `warehouse_transfer_out` ledger movements. Destination stock remains unchanged while in transit.
  5. `received` — adds stock to **destination warehouse ONLY** via `warehouse_transfer_in` carrying exact dispatched `unit_cost`.
  6. `cancelled` — allowed prior to dispatch.
- Full transfer history retained per tenant with `FORCE RLS`.
