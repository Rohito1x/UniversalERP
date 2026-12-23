# HR Administrator & Employee Self-Service Guide

## HR Administrator (`/hr` & `/payroll`)
1. Create departments and designations under **Departments**.
2. Register employees (sequential IDs auto-generated using `hr_settings.employee_id_prefix`).
3. Configure leave types, shifts (including overnight shifts), and attendance logs.
4. Approve/reject leave applications — approved leaves automatically update `leave_balances` and mark `hr_attendance_records` as `on_leave`.
5. Configure versioned Nepal/global payroll tax slabs under **Payroll → Tax Rules**.
6. Create payroll period → Run draft → Finalize & Post (posts balanced Phase 6 GL journal + generates immutable payslips).

## Employee Self-Service (`/hr` → Self-Service tab)
- Employees (`member` role with `hr:self`) can view only their own profile (`/api/v1/hr/me/profile`), leave balances (`/me/leave-balances`), notifications (`/me/notifications`), apply for leave, and view/download strictly their own payslips (`/api/v1/payroll/payslips`).
- Access to other employees' payslips, documents, or payroll processing endpoints returns `403`.
