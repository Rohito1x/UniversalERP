# Security Architecture & Threat Model

**Standard Alignment:** OWASP ASVS Level 2 (Enterprise Financial SaaS baseline)  
**Classification:** Security-sensitive multi-tenant financial application

---

## 1. Security Pillars

1. **Defense-in-Depth Tenant Isolation:** Application-layer scoping + composite `(tenant_id, id)` FKs + PostgreSQL RLS with `NOBYPASSRLS` runtime role + Redis/Celery/S3 prefixing. See [TENANT_ISOLATION.md](TENANT_ISOLATION.md).
2. **Financial Immutability:** Posted journals, stock movements, and issued invoices cannot be silently edited or deleted; corrections occur exclusively via reversals, credit notes, debit notes, and compensating movements.
3. **Zero Trust Toward Clients:** Backend recomputes all prices, discounts, taxes, invoice totals, balances, permissions, subscription quotas, and tenant identity. Payment success is verified server-side only.
4. **Least Privilege & Secret Hygiene:** Runtime DB role (`erp_app`) has no DDL or superuser rights. Secrets come strictly from environment/vault (never committed). Structured JSON logs automatically redact sensitive fields.

## 2. Authentication & Session Design (Implemented — Phase 2)

See full details in [AUTHENTICATION.md](AUTHENTICATION.md) and [DATABASE_SECURITY.md](DATABASE_SECURITY.md).

- **Password Hashing:** `Argon2id` (`argon2-cffi`, 64 MiB memory, `time_cost=3`, `parallelism=2`), plus dummy Argon2id verification on unknown emails.
- **Access Tokens:** Short-lived JWT (15 min default), strict algorithm pinning (`HS256` dev; `RS256`/`EdDSA` configurable), carrying `sub`, `sid`, `tid`, `jti`, `iat`, `exp`, `iss`, `aud`, `typ="access"`, and `amr`. Every protected request verifies active server-side session state.
- **Refresh Tokens:** 48-byte CSPRNG opaque tokens stored hashed (`SHA-256`) in `refresh_tokens`, rotated atomically (`SELECT ... FOR UPDATE`) with reuse-detection family + session revocation. Web browsers receive `HttpOnly; SameSite=Lax; Secure` (mandatory `True` in prod) cookies scoped to `/api/v1/auth` with `Origin` CSRF validation; mobile/API clients use JSON/Bearer.
- **Brute-Force & Enumeration Protection:** Atomic Redis per-IP rate limiting (fails closed `503` if Redis is down), per-email account lockout (`5` failures → `15` min `429`), uniform responses on `/forgot-password` and `/login`.
- **MFA:** TOTP (RFC 6238 via `pyotp`) with Fernet-encrypted secrets at rest (`user_mfa.encrypted_secret`). Backup recovery codes and mandatory Super Admin MFA arrive in Phase 9.

## 3. STRIDE Threat Model Summary

| Threat | Surface | Mitigation | Phase |
| --- | --- | --- | --- |
| **Spoofing** | Stolen JWT / forged webhook / fake payment return | Short TTL JWT, refresh rotation + family revocation, MFA, HMAC/signature webhook validation, server-side gateway verification | 2, 10 |
| **Tampering** | Modified totals, invoice edits, cross-tenant FK injection | Backend recalculation, DB `CHECK` & immutability triggers, composite `(tenant_id, id)` FKs, `Idempotency-Key` | 5, 6 |
| **Repudiation** | Disputed approval, posted entry, or Super Admin view | Append-only `audit_logs` with `actor_user_id`, `impersonation_session_id`, IP, `request_id`, before/after diff | 2, 9 |
| **Information Disclosure** | Cross-tenant IDOR, error trace leaks, S3 URL guessing, log secrets | RLS fail-closed, uniform 404/403, pre-signed short-lived S3 URLs, generic error handler, log redaction processor | 1, 2 |
| **Denial of Service** | Heavy report exports, login floods, large upload bombs | Redis rate limits, upload byte/dimension limits, Celery async exports, statement timeouts, bounded DB pool | 1, 3, 12 |
| **Elevation of Privilege** | Tenant user hitting `/admin/*` or bypassing plan/branch limits | Explicit server-side RBAC + branch scope checks, separate `is_platform_admin` + MFA + audited support sessions, `erp_app` `NOBYPASSRLS` | 2, 9 |

## 4. File Upload Security (Phase 3)

Mandatory logo and legal document uploads pass all gates before being marked active:

1. Strict size ceiling (e.g., 5 MB logos, 15 MB legal documents).
2. Allowlisted extensions + **server-side magic-byte MIME verification** (never trust `Content-Type` header or filename).
3. Image decode/re-encode via Pillow with pixel-dimension bomb caps (strips EXIF metadata). SVG **blocked by default** unless strict sanitizer pipeline is explicitly enabled and verified.
4. Generated UUID object keys — original filenames are never used on filesystem or S3 paths.
5. Malware scanning hook (`ClamAV` daemon/scanner integration before marking `files.scan_status = 'clean'`).
6. Private bucket storage; `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff` on downloads.

## 5. Web & API Hardening (Baseline active in Phase 1)

- Security headers middleware: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, and `Strict-Transport-Security` when `ENABLE_HSTS=true` (production TLS).
- Strict CORS origin allowlist (never `*` with credentials).
- Celery restricted to `json` serializer only (no `pickle` RCE vector).
- Parameterized SQL exclusively via SQLAlchemy 2.x bind parameters (zero string interpolation).
- SSRF protections for outbound webhook/integration calls (Phase 10): scheme allowlist (`https`), DNS resolution check rejecting loopback/private/link-local/metadata IP ranges.
- Dependency scanning & static checks (`ruff`, `mypy`, `pip-audit`/`bandit`, `npm audit`) integrated into CI/Phase 12 hardening.

## 6. Super Admin Break-Glass Policy (Phase 9)

There is **no hidden backdoor**. Any Platform Super Admin access into a specific tenant's business data requires:

1. Authenticated MFA session with explicit `admin.support.access` permission.
2. Recorded reason / support ticket reference.
3. Time-bounded session token (`impersonation_session_id`) visible to the tenant's audit log.
4. Explicit tenant notification according to policy.
