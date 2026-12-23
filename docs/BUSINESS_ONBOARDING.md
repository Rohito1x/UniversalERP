# Business Registration & Onboarding System — Phase 3

**Status:** Implemented & Verified (Tests passing on PostgreSQL 17 `NOBYPASSRLS` + Redis 7 + Next.js build)  
**Migration:** `0003_business_onboarding`

---

## 1. 7-Step Onboarding Workflow

Implemented in `backend/app/business/service.py` and `frontend/src/app/onboarding/page.tsx`:

1. **Owner Information:** Full name, email, phone, designation, contact address. Authenticated user is automatically linked as `owner` inside `tenant_users`.
2. **Business Information:** Legal name, trading name, registration number, configurable business type, country, province/state, district, municipality/city, ward, street, postal code, phone, email, website, establishment date, employee count, branch count, **multiple industries**, and category. Reference catalog seeded for Nepal (7 provinces, major districts/municipalities, 10 industries) plus international baseline (`IN`, `US`, `GB`).
3. **Legal & Tax Information:** Driven by country compliance adapter (`backend/app/taxation/adapters.py`). For Nepal (`NP`), validates PAN (9 numeric digits when supplied) and requires VAT number **only** when `is_vat_registered = true`. Zero invented government API verification endpoints.
4. **Mandatory Business Logo:** PNG or JPEG only (SVG blocked until audited sanitizer exists), magic-byte signature verification, malware scan hook, Pillow decode + decompression bomb limit (`16 MP`), optional server-side crop, EXIF-stripping re-encode, randomized private S3 storage key. **Submission is rejected (`400 ONBOARDING_INCOMPLETE`) without a valid clean logo.**
5. **Legal Document Management:** Dynamic requirement checklist computed from `(country, industries, business_type)` in `business_document_requirements`. Supports PDF, PNG, JPEG uploads, metadata (document number, issuing authority, issue/expiry dates), replacement retaining historical records (`replaces_document_id`, `is_current=false`), and removal while editable.
6. **Business Configuration:** Currency (`NPR` default for Nepal), timezone (`Asia/Kathmandu`), fiscal year label (`2083/84`), language (`en`/`ne`), invoice prefix & numbering preferences, default payment methods, working hours, and branch configuration.
7. **Application Review & Submit:** Displays complete summary and missing items checklist. Submission locks editing (`draft`/`additional_information_required`/`rejected` → `submitted`).

## 2. Workspace Gating

- Newly created onboarding tenants begin with `tenants.status = 'pending'`.
- `POST /api/v1/tenants/switch` rejects unapproved/pending tenants with `403 TENANT_NOT_ACTIVE`.
- Only after an authorized platform administrator approves the application does the atomic activation transition `tenants.status → 'active'`.
- Owners monitor progress and resubmit corrections at `/onboarding/status`.
