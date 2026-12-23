# Phase 8 HR & Payroll API Documentation

29 REST endpoint paths under `/api/v1/hr/*` and `/api/v1/payroll/*` (267 total OpenAPI paths).

## HR (`/api/v1/hr`)
- `GET /dashboard`
- `GET/POST /departments`, `GET/POST /designations`
- `GET/POST /employees`, `POST /employees/{id}/documents` (private S3 upload)
- `GET/POST /shifts`, `GET/POST /attendance`
- `GET/POST /leave-types`, `GET /leaves`, `POST /leaves/apply`, `POST /leaves/{id}/decide`
- `GET /me/profile`, `GET /me/leave-balances`, `GET /me/notifications` (ESS)
- `POST /jobs`, `POST /applications`, `POST /applications/{id}/hire` (atomic conversion, no duplicates)
- `POST /performance/cycles`
- `GET /reports/employees-export` (CSV export)

## Payroll (`/api/v1/payroll`)
- `GET/POST /tax-rules`, `GET/POST /periods`, `GET /runs`
- `POST /periods/{period_id}/run` (draft run with duplicate prevention)
- `POST /runs/{run_id}/finalize` (balanced GL journal + immutable payslips + notifications)
- `POST /runs/{run_id}/reverse` (Phase 6 journal reversal + audit log)
- `GET/POST /loans`, `POST /advances`
- `GET /payslips`, `GET /payslips/{id}/pdf` (strict self-only check for employees without `payroll:read`)
