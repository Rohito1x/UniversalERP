# IT & Consultancy ERP (Sub-phase 7J)

Implemented in `backend/app/industries/consultancy/`, router `/api/v1/consultancy/*`, frontend `/consultancy`.

## Capabilities
- Service projects (`service_projects`), tasks (`service_tasks`), retainer contracts (`service_contracts`), billable timesheets (`timesheets`), and SLA support tickets (`support_tickets`).
- **Timesheet Billing:** `POST /api/v1/consultancy/projects/{id}/bill` aggregates all unbilled billable hours × hourly rate, posts an idempotent Phase 6 GL journal (`Dr AR 1100, Cr Service Revenue 4010`), and marks timesheets billed.
