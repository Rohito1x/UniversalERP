# Agriculture ERP (Sub-phase 7I)

Implemented in `backend/app/industries/agriculture/`, router `/api/v1/agriculture/*`, frontend `/agriculture`.

## Capabilities
- Farms (`farms`), plots (`farm_plots`), seasonal crop cycles (`crop_records`), harvest yields (`harvest_records`), and agricultural activities (`agricultural_activities`).
- Crop input costs post directly to Phase 6 GL (`Dr Purchase Expenses 5010, Cr Cash 1000`).
- Harvest recording marks crops `harvested` and tracks total yield in kg across seasons.
