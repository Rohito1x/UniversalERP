# Authentication & Session Security — Phase 2

**Status:** Implemented & Verified (Tests passing on real PostgreSQL 17 + Redis 7)  
**Primary Implementation:** `backend/app/auth/` · `backend/app/api/v1/auth.py` · `backend/app/api/v1/users.py`

---

## 1. Password Hashing & Credential Protection

- **Algorithm:** `Argon2id` (`argon2-cffi`, `Type.ID`, `hash_len=32`, `salt_len=16`).
- **Default Parameters (OWASP-aligned):** `time_cost=3`, `memory_cost=65536 KiB` (64 MiB), `parallelism=2` (configurable via env; lowered only in automated tests).
- **Plaintext Passwords:** Never stored, logged, or returned. Automatic rehash check runs on login when parameters are upgraded.
- **Timing-Attack Mitigation:** Unknown-email logins execute `verify_dummy_password()` to equalize Argon2id CPU time against valid-user password mismatches.
- **Password Policy:** 10–128 characters, requiring uppercase, lowercase, and digit characters.

## 2. Token Lifecycle

| Token Type | Format | Storage | TTL Default | Revocation / Rotation |
| --- | --- | --- | --- | --- |
| **Access Token (JWT)** | Signed JWT (`HS256` default; `RS256`/`EdDSA` supported) with `sub`, `sid`, `tid` (optional active workspace), `jti`, `typ="access"`, `amr`, `iss`, `aud`, `iat`, `exp` | Client memory / Bearer header (stateless crypto + stateful `sid` session check!) | 15 minutes | Immediately invalidated when linked `user_sessions.revoked_at` is set (logout, password reset, suspension, token reuse) |
| **Refresh Token** | 48-byte CSPRNG opaque token | **SHA-256 hash only** in `refresh_tokens.token_hash`; sent in JSON body **and** `HttpOnly` cookie (`erp_refresh_token`, path `/api/v1/auth`, `SameSite=Lax`, `Secure` forced `True` in production) | 14 days | Rotated atomically on every `/refresh` (`SELECT ... FOR UPDATE`), chained via `replaced_by_id` inside `token_family_id` |
| **Email Verification** | 32-byte CSPRNG opaque token | SHA-256 hash in `email_verifications` | 24 hours | Single-use (`verified_at` checked under row lock) |
| **Password Reset** | 32-byte CSPRNG opaque token | SHA-256 hash in `password_reset_tokens` | 30 minutes | Single-use (`used_at`); resets password, invalidates other reset tokens, **revokes all active sessions & refresh tokens**, clears lockout |

### Refresh Token Reuse Detection
If a previously rotated or revoked refresh token is presented to `POST /api/v1/auth/refresh`, the backend:
1. Detects `revoked_at IS NOT NULL OR replaced_by_id IS NOT NULL`.
2. Atomically revokes **every** unrevoked token in that `token_family_id` AND the linked `user_sessions` record.
3. Commits the revocation immediately and returns `401 REFRESH_TOKEN_REUSED`.
4. Logs a redacted warning event (`refresh_token_reuse_detected`).

## 3. Authentication & Security Controls

- **Rate Limiting (Redis):** Fixed-window per-IP limits on `/login`, `/forgot-password` (atomic `INCR` + `EXPIRE NX`). Fails safely (`503 SERVICE_UNAVAILABLE`) if Redis is unreachable.
- **Account Lockout:** Per-normalized-email failure counter (default `5` failures → `15` min `429 ACCOUNT_LOCKED`). Cleared on successful login or password reset.
- **User Enumeration Protection:**
  - `POST /api/v1/auth/forgot-password` returns the exact same `200` message regardless of whether the email exists.
  - `POST /api/v1/auth/login` returns identical `401 INVALID_CREDENTIALS` and burns dummy Argon2id time for unknown accounts.
- **Cookie CSRF Protection:** Cookie-authenticated `POST /api/v1/auth/refresh` and `POST /api/v1/auth/logout` verify the `Origin` header (when present) against `CORS_ORIGINS`.
- **MFA Foundation (TOTP):**
  - `POST /api/v1/auth/mfa/enroll` generates a TOTP secret (`pyotp`) and stores it **Fernet-encrypted at rest** in `user_mfa.encrypted_secret` (using `MFA_ENCRYPTION_KEY` or HKDF-SHA256 derived key from `SECRET_KEY`).
  - `POST /api/v1/auth/mfa/verify` enables MFA (`enabled=true`, `verified_at=now()`).
  - Once enabled, `/login` requires a valid TOTP code (`401 MFA_REQUIRED` / `INVALID_MFA_CODE`) and records `amr: ["pwd", "totp"]`.
  - `POST /api/v1/auth/mfa/disable` requires both current password and valid TOTP code.
- **Account Suspension & Recovery:** `suspend_user_account()` marks `is_suspended=true` and immediately revokes all active sessions (`401` on revoked token, `403 ACCOUNT_SUSPENDED` on login). `recover_user_account()` restores access (internal service hooks ready for Phase 9 admin/recovery routes).

## 4. Known Phase 2 Limitations

- **Email Delivery Provider:** Live SMTP/SES dispatch is scheduled for Phase 8–9 (`Notifications`). `NullAuthEmailDispatcher` logs only non-sensitive metadata (`recipient_domain`), never plaintext tokens. Tests inject an in-memory capture dispatcher.
- **MFA Backup Recovery Codes:** Single-use hashed backup codes and mandatory Super Admin MFA enforcement will be completed alongside Phase 9.
- **Asymmetric Keys (RS256/EdDSA):** Supported by `JWT_ALGORITHM` config; local dev defaults to `HS256`. Production key rotation/JWKS provisioning belongs to Phase 13.
- **IP Extraction Behind Reverse Proxy:** `get_client_ip()` uses peer socket host; Phase 13 Nginx deployment must configure explicit trusted proxy forwarding (`--forwarded-allow-ips`).
