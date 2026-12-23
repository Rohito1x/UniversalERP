# Manufacturing ERP (Sub-phase 7E)

Implemented in `backend/app/industries/manufacturing/`, router `/api/v1/manufacturing/*`, frontend `/manufacturing`.

## Capabilities
- Bills of Materials (`bills_of_materials`, `bom_items`) supporting configurable scrap percentages.
- Production work orders (`production_orders`) with calculated raw material requirements (`production_materials`).
- Atomic raw-material issue (`POST /work-orders/{id}/issue`) deducting stock from shared Phase 5 warehouses with idempotency keys and capturing actual material costs.
- Quality control inspections (`quality_inspections`: `pass`/`fail`/`conditional`, gated by `manufacturing:qc`).
- Finished-goods completion (`POST /work-orders/{id}/complete`) receiving output stock into shared inventory at actual unit cost (`actual_material_cost / produced_qty`).
