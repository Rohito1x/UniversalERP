# Healthcare ERP (Sub-phase 7D)

Implemented in `backend/app/industries/healthcare/`, router `/api/v1/healthcare/*`, frontend `/healthcare`.

## Capabilities & Security Boundaries
- Departments, doctors, patients, appointments, clinical visits, prescriptions, lab requests/results, and secure patient document metadata.
- **Strong RBAC:** `viewer` has no healthcare access; `member` cannot read clinical visits, prescriptions, or lab results (`healthcare:clinical_read` / `healthcare:lab` restricted to authorized roles).
- **Append-only Clinical Audit Trail:** `clinical_access_logs` is RLS-protected with `UPDATE` and `DELETE` denied.
- **GL Integration:** Consultation fees post automatically to Phase 6 accounting (`Dr Cash 1000, Cr Service Revenue 4010`).
- **Scope Disclaimer:** Administrative & clinical documentation foundation only; NO automated diagnosis or treatment recommendations.
