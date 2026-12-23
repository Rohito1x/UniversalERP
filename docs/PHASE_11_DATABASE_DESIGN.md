# Phase 11 Database Design (`0011_supply_chain_procurement`)

31 normalized tenant-owned tables created with `ENABLE + FORCE ROW LEVEL SECURITY` and `erp_app` grants:
- **11A Supplier Extensions & Portal:** `scm_supplier_profiles`, `scm_supplier_contacts`, `scm_supplier_documents`, `scm_supplier_products`, `scm_supplier_performance_reviews`, `scm_supplier_portal_accounts`
- **11B Procurement & RFQ:** `scm_purchase_requisitions`, `scm_purchase_requisition_items`, `scm_rfqs`, `scm_rfq_suppliers`, `scm_supplier_quotations`, `scm_supplier_quotation_items`, `scm_po_amendments`
- **11C Incoming QC:** `scm_quality_inspections`, `scm_quality_inspection_results`
- **11D Warehouse, Replenishment, Batch/Serial & Counts:** `scm_warehouse_zones`, `scm_stock_transfer_events` (append-only), `scm_replenishment_rules`, `scm_forecast_records`, `scm_inventory_batches`, `scm_inventory_serials`, `scm_count_sessions`, `scm_count_items`, `scm_adjustment_records`
- **11E Landed Cost & Logistics:** `scm_landed_costs`, `scm_landed_cost_allocations`, `scm_shipments`, `scm_shipment_items`, `scm_shipment_events` (append-only)
- **11F 3-Way Match & Audit:** `scm_invoice_matches`, `scm_audit_logs` (append-only)
