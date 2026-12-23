# HR & Payroll Database Design (Migration `0008_hr_payroll_workforce`)

43 normalized tenant-owned tables created in `0008_hr_payroll_workforce`:
- **8A Org & Employees:** `hr_settings`, `departments`, `designations`, `employees`, `employee_profiles`, `employee_contacts`, `employee_employment_history`, `employee_salary_history`, `employee_documents`
- **8B Shifts & Attendance:** `employee_shifts`, `shift_assignments`, `hr_holidays`, `hr_attendance_records` (named distinctly from Education's `attendance_records`), `attendance_corrections`
- **8C Leave:** `leave_types`, `leave_policies`, `leave_balances`, `leave_applications`, `leave_approvals`
- **8E Requests & Announcements:** `hr_requests`, `hr_approvals`, `company_announcements`
- **8F Performance & Recruitment:** `performance_cycles`, `employee_goals`, `performance_reviews`, `job_positions`, `job_applications`, `interviews`, `onboarding_tasks`
- **Notifications & Audit:** `in_app_notifications`, `hr_audit_logs` (append-only RLS)
- **8D Payroll:** `payroll_tax_rules`, `payroll_periods`, `salary_structures`, `salary_components`, `employee_salary_structures`, `payroll_runs`, `payroll_items`, `payroll_earnings`, `payroll_deductions`, `employee_loans`, `salary_advances`, `employee_payslips`

All 43 tables enforce `ENABLE + FORCE ROW LEVEL SECURITY` with `erp_app` grants.
