# Business Verification & Activation Workflow — Phase 3

**Primary Code:** `backend/app/business/verification_service.py` · `backend/app/api/v1/admin_onboarding.py` · `frontend/src/app/admin/onboarding/page.tsx`

---

## 1. Status State Machine

- **Application Statuses:** `draft`, `submitted`, `under_review`, `additional_information_required`, `approved`, `rejected`, `suspended`.
- **Editable by Owner:** `draft`, `additional_information_required`, `rejected` (locked once `submitted`, `under_review`, or `approved`).
- **Transitions:**
  - Owner `submit`: editable → `submitted` (validates mandatory logo, required docs, tax rules).
  - Admin `start-review`: `submitted` / `additional_information_required` → `under_review`.
  - Admin `request-information`: `submitted` / `under_review` → `additional_information_required` (requires comments, unlocks owner resubmission).
  - Admin `reject`: `submitted` / `under_review` / `additional_information_required` → `rejected` (requires `reason`, unlocks owner resubmission).
  - Admin `approve`: `submitted` / `under_review` → `approved` + atomic tenant activation!

## 2. Authorization & Segregation of Duties

- Every `/api/v1/admin/onboarding/*` endpoint enforces `require_platform_admin` (`users.is_platform_admin = true`, active, non-suspended).
- **No backdoor:** PostgreSQL `app_is_platform_admin()` checks `current_setting('app.current_admin_mode', true) = 'on'` **AND** verifies directly against `users.is_platform_admin = true` inside the database — spoofing the GUC for a non-admin user returns `false`.
- **Segregation of Duties:** Administrators cannot approve or reject their own business application (`403 SELF_APPROVAL_FORBIDDEN` / `SELF_REVIEW_FORBIDDEN`).
- **Internal Notes:** `business_onboarding_applications.internal_notes` is never serialized on owner `/onboarding/applications/me*` endpoints.
- **Full Auditing:** Every admin view, logo preview, document download, note, approval, rejection, and info request appends a `tenant_audit_events` record (and status changes append `business_verification_history`).

## 3. Atomic, Idempotent Tenant Activation

`approve_and_activate_application()` runs inside one PostgreSQL transaction holding `SELECT ... FOR UPDATE` locks on both the application and tenant rows:
1. If already `approved` and `tenants.status = 'active'`, returns idempotently without duplicate events.
2. Re-verifies active clean logo, business profile, active non-suspended owner, and **every required document approved**.
3. Ensures active owner membership in `tenant_users`.
4. Initializes `business_settings` planned industry module list reference (`initialized_industry_modules`), active logo ID, and invoice numbering defaults.
5. Sets `tenants.status = 'active'`, `application_status = 'approved'`, timestamps.
6. Writes `business_verification_history`, `tenant_audit_events` (`tenant.activated`), and `outbox_events` (`onboarding.approved`).
7. Commits atomically (any error rolls back completely — zero partial activation).
8. Post-commit best-effort enqueues Celery task `app.workers.tasks.onboarding.dispatch_outbox_event` (runs inside `tenant_task_session()`); if broker is unreachable, row stays `pending` for retry.
