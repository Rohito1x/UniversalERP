# Employee Self-Service (ESS) Guide

Employees with the `member` role receive the granular `hr:self` permission (read-only `viewer` roles do **not** receive `hr:self`).

## Available Self-Service Capabilities (`/hr` → Self-Service Tab)
- **Profile View:** `GET /api/v1/hr/me/profile` returns only the authenticated user's linked employee record within the active tenant.
- **Leave Balances & Applications:** `GET /api/v1/hr/me/leave-balances` shows current entitled, used, and remaining balances; employees can submit leave requests via `POST /api/v1/hr/leaves/apply`.
- **Notifications:** `GET /api/v1/hr/me/notifications` lists tenant-scoped in-app notifications (leave decisions, payslip availability, reminders).
- **Payslips & PDF Download:** `GET /api/v1/payroll/payslips` and `GET /api/v1/payroll/payslips/{id}/pdf` enforce strict object-level authorization — employees without `payroll:read` can access **only** their own immutable payslip snapshots.

## Access Boundaries
- Viewing another employee's payslip, private document, or HR/payroll administrative endpoint returns `403 Forbidden`.
- All queries execute under PostgreSQL transaction-local tenant context (`app.current_tenant_id`) with `ENABLE + FORCE ROW LEVEL SECURITY`.
