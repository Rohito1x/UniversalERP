# Construction ERP (Sub-phase 7F)

Implemented in `backend/app/industries/construction/`, router `/api/v1/construction/*`, frontend `/construction`.

## Capabilities
- Project registry (`construction_projects`), sites (`project_sites`), tasks, budgets, milestones, materials, and site expenses (`project_expenses`).
- Project expenses post directly to Phase 6 GL (`Dr Operating Expenses 5700, Cr Cash/Bank`) and atomically increment `actual_cost`.
- Dashboard reports total budget, total actual cost, and budget variance.
