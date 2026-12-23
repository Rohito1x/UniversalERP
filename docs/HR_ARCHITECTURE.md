# HR & Payroll Architecture (Phase 8)

Implemented as two cohesive backend packages within the modular monolith:
- `backend/app/hr/` — Organization, Employees, Documents, Shifts, Attendance, Biometric Adapter Interface, Leave, ESS, HR Requests, Recruitment, Performance, Notifications & Append-only Audit Trail.
- `backend/app/payroll/` — Versioned Nepal/Global Tax Rules, Payroll Periods, Salary Structures, Loans, Advances, Payroll Runs, Balanced Phase 6 GL Posting, Immutable Payslips & PDF Engine.

## Reuse of Existing Infrastructure
- Phase 2/3: JWT auth, tenant context, `ENABLE + FORCE ROW LEVEL SECURITY`, `erp_app` restricted role, private S3 storage (`validate_and_sanitize_document` + `get_object_storage`).
- Phase 4: `module_registry` (`employees` → `/hr`, `payroll` → `/payroll`), dynamic branding tokens.
- Phase 5: Atomic `next_document_number()` for employee codes (`EMP-*`), payroll runs (`PR-*`), payslips (`SLP-*`).
- Phase 6: `create_journal_internal()` and `reverse_journal_entry()` using strict `Decimal` + `NUMERIC(19,4)`.
