# Business Logo Upload Security — Phase 3

## Controls Implemented (`backend/app/business/file_security.py`)
1. **Compulsory Requirement:** Onboarding submission and workspace activation both reject applications missing an active clean logo (`400 ONBOARDING_INCOMPLETE` / `MANDATORY_LOGO_MISSING`).
2. **Allowlisted Formats:** **PNG, JPG, JPEG only**. **SVG is intentionally blocked** (`400 UNSUPPORTED_FILE_TYPE`) unless an audited XML/SVG sanitizer sandbox is added in a future release.
3. **Bounded Reads & Size Cap:** `5 MB` limit (`LOGO_MAX_BYTES`) enforced while streaming (`upload.read(max_bytes + 1)`).
4. **Magic-Byte Signature Verification:** Validates `\x89PNG\r\n\x1a\n` or `\xff\xd8\xff` — never trusts file extensions or client `Content-Type`.
5. **Decompression Bomb & Dimension Limits:** `Image.MAX_IMAGE_PIXELS = 16_000_000`; dimensions must fall within `64x64` to `4096x4096` pixels.
6. **Malware Scanning:** Blocks EICAR signature and executable headers; integrates with ClamAV daemon when `CLAMAV_HOST` is configured (fails closed `503` if configured daemon is unreachable).
7. **Server-Side Cropping & Full Re-Encoding:** Optional crop coordinates validated inside image bounds; images are transposed (`ImageOps.exif_transpose`) and freshly re-encoded to PNG/JPEG stripping all EXIF metadata and trailing polyglot payloads.
8. **Private Storage & One-Active Constraint:** Stored under randomized UUID key `tenants/{tenant_id}/branding/logo/{uuid}.{ext}` with `ACL="private"`. Partial unique index `ix_business_logos_one_active_per_tenant` guarantees at most one active logo per tenant.
9. **Authenticated Preview:** Frontend renders logos via `AuthBlobImage` fetching `/api/v1/onboarding/logo/content` (or admin equivalent) with Bearer Authorization header and revocable `URL.createObjectURL` — never embedding secrets in URLs or exposing public bucket paths.
