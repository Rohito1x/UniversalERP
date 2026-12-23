# Education ERP (Sub-phase 7C)

Implemented in `backend/app/industries/education/`, router `/api/v1/education/*`, frontend `/education`.

## Capabilities
- Academic years, classes, sections, subjects, teachers, students, guardians, enrollments.
- Daily student & teacher attendance (`present`, `absent`, `late`, `excused`).
- **Timetable conflict prevention:** `POST /api/v1/education/timetable` blocks scheduling the same teacher OR classroom in overlapping day + period slots (`409 TIMETABLE_CONFLICT`).
- Examinations, configurable `grade_scales`, marks entry & automatic grade resolution.
- Fee structures & collection (`POST /api/v1/education/fees/collect`) integrated with Phase 6 GL (`Dr Cash/Bank, Cr Service Revenue 4010`).
- **Parent/Student Portal Authorization:** `assert_student_portal_access()` restricts non-admin users strictly to their own student record or linked `student_guardians` children.
