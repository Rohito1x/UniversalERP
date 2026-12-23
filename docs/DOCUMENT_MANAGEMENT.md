# Legal Document Management & Dynamic Requirements — Phase 3

## 1. Dynamic Requirement Engine
Rules live in `business_document_requirements` keyed by:
- `country_id` (required)
- `industry_id` (nullable = applies to all industries in that country)
- `business_type` (nullable = applies to all business types)
- `is_required` + `validity_rules` JSONB (e.g., `{"conditional_field": "is_vat_registered"}`, `{"require_document_number": true}`, `{"require_expiry_date": true}`)

Seeded defaults cover Nepal (`business_registration_certificate`, `pan_certificate`, conditional `vat_certificate`, optional `local_government_registration`, mandatory `industry_license` for `healthcare_clinic`, `education_school`, and `manufacturing`), plus international baselines (`IN`, `US`, `GB`). Platform admins can add new rules dynamically via `POST /api/v1/admin/onboarding/document-requirements`.

## 2. Upload Validation & Private Storage
- **Allowed formats:** `PDF`, `PNG`, `JPEG` only (SVG/EXE/HTML/JS rejected).
- **Size limit:** `15 MB` (`DOCUMENT_MAX_BYTES`), enforced with bounded stream reading (`read(max_bytes + 1)`).
- **Signature checks:** `%PDF-`, PNG magic, JPEG magic. PDFs containing `/JavaScript`, `/JS `, `/JS(`, or `/Launch` are rejected. Images are decoded & re-encoded via Pillow (stripping EXIF/polyglots).
- **Malware scanning:** EICAR test signature + executable magic headers checked unconditionally; optional `ClamAV` TCP daemon hook via `CLAMAV_HOST` / `CLAMAV_PORT`.
- **Storage layout:** Private S3-compatible bucket (`ACL="private"`), randomized UUID keys:
  `tenants/{tenant_id}/documents/{doc_type}/{uuid}.{ext}`
- **Access control:** Raw `storage_key` is never exposed in API JSON. Downloads stream exclusively through authenticated backend endpoints enforcing tenant membership (or `is_platform_admin`), `assert_key_belongs_to_tenant()`, `X-Content-Type-Options: nosniff`, `Content-Disposition: attachment`, and `Cache-Control: private, no-store`, while writing `tenant_audit_events`.

## 3. Versioning & Replacement History
Uploading a new document for the same `document_type` marks the previous row `is_current = false` and links `replaces_document_id` to the old row. Historical verification statuses and rejection reasons are permanently retained.
