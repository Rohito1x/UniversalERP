# Transportation & Fleet ERP (Sub-phase 7H)

Implemented in `backend/app/industries/transport/`, router `/api/v1/transport/*`, frontend `/transport`.

## Capabilities
- Vehicles (`vehicles`), drivers (`drivers`), trips (`trips`), fuel logs (`fuel_records`), and preventive maintenance (`vehicle_maintenance`).
- Fuel records post automatically to Phase 6 GL (`Dr Transportation & Logistics 5500, Cr Cash 1000`).
- **Expiry Alerts:** Dashboard returns upcoming insurance and driver license expirations within configurable `alert_days` (default 30).
- **Hardware Disclaimer:** GPS tracking / third-party telematics are disabled unless separately configured (`gps_tracking_enabled = false`).
