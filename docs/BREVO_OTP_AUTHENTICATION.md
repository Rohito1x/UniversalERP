# Brevo Email OTP Authentication

## Overview

Universal ERP SaaS supports passwordless sign-in, email verification, and password-reset OTP flows backed by **Brevo's Transactional Email API** (`POST https://api.brevo.com/v3/smtp/email`).

## Environment Variables (`.env`)

Add these variables to your local `.env` (or production secret manager — **never commit real keys to Git**):

```env
BREVO_API_KEY=xkeysib-YOUR_BREVO_API_KEY
BREVO_SENDER_EMAIL=noreply@yourdomain.com
BREVO_SENDER_NAME="Universal ERP SaaS"
OTP_CODE_LENGTH=6
OTP_TTL_MINUTES=10
OTP_MAX_ATTEMPTS=5
OTP_RESEND_COOLDOWN_SECONDS=60
```

Restart the backend after setting them:

```powershell
docker compose up -d backend
```

## Security Guarantees

- **No plaintext OTP storage:** Codes are hashed with keyed **HMAC-SHA256** and a unique per-code 128-bit salt in `email_otp_codes`.
- **Constant-time verification:** Uses `hmac.compare_digest()`.
- **CSPRNG generation:** Uses `secrets.randbelow(10)`.
- **Single-use & atomic:** Locked with `SELECT ... FOR UPDATE`; previous unconsumed codes for the same `(user_id, purpose)` are invalidated on resend.
- **Brute-force protection:** Redis IP rate limits, 60-second resend cooldown, and 5-attempt lockout per OTP.
- **Enumeration-safe:** `POST /api/v1/auth/otp/request` never reveals whether an email exists.
- **No fake deliveries:** When `BREVO_API_KEY` or `BREVO_SENDER_EMAIL` is unset, `production` returns `503 BREVO_NOT_CONFIGURED`, and `development` explicitly returns `delivery_status: "unconfigured"`.
- **Full session & platform routing:** Successful `login` OTP verification issues the standard JWT access token + rotating HttpOnly refresh cookie and flows directly through Industry Platform Selection (`/select-platform` or the tenant's dashboard route).

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/auth/otp/status` | Non-secret Brevo configuration status |
| `POST` | `/api/v1/auth/otp/request` | Send numeric OTP (`login`, `verify_email`, `password_reset`) |
| `POST` | `/api/v1/auth/otp/verify` | Verify OTP; returns JWT+cookie (`login`), confirms email (`verify_email`), or returns single-use `reset_token` (`password_reset`) |
