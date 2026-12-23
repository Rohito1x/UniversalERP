"""Brevo Email OTP generation, hashing, rate-limiting, dispatch, and verification."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import desc, select, update
from sqlalchemy.orm import Session

from app.auth.brevo import is_brevo_configured
from app.auth.dispatcher import AuthEmailDispatcher, get_auth_email_dispatcher
from app.auth.models import EmailOTPCode, LoginHistory, PasswordResetToken, User
from app.auth.rate_limit import enforce_ip_rate_limit
from app.auth.schemas import AuthTokenResponse
from app.auth.security import generate_opaque_token, hash_token, normalize_email
from app.auth.service import _issue_session_and_tokens
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger

logger = get_logger("app.auth.otp")

OtpPurpose = Literal["login", "verify_email", "password_reset"]

GENERIC_OTP_REQUEST_MESSAGE = (
    "If an active account matches that email address, a one-time verification code has been sent."
)


class OtpStatusResponse(BaseModel):
    provider: str
    configured: bool
    sender_configured: bool
    otp_length: int
    otp_ttl_minutes: int
    resend_cooldown_seconds: int
    max_attempts: int


class OtpRequestPayload(BaseModel):
    email: EmailStr
    purpose: OtpPurpose = "login"


class OtpRequestResponse(BaseModel):
    message: str
    delivery_status: Literal["sent", "unconfigured", "suppressed"]
    expires_in_seconds: int
    resend_after_seconds: int


class OtpVerifyPayload(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=8, pattern=r"^\d{6,8}$")
    purpose: OtpPurpose = "login"
    device_name: str | None = Field(default="Web ERP Browser", max_length=200)
    device_type: Literal["web", "mobile", "desktop", "api"] = "web"


class OtpVerifyResponse(BaseModel):
    verified: bool
    purpose: OtpPurpose
    message: str
    auth: AuthTokenResponse | None = None
    reset_token: str | None = None


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _safe_ip(raw_ip: str | None) -> str | None:
    if not raw_ip:
        return None
    try:
        return str(ipaddress.ip_address(raw_ip.strip()))
    except ValueError:
        return None


def generate_numeric_otp(length: int = 6) -> str:
    """Generate a cryptographically random numeric OTP using secrets.randbelow."""
    if length < 6 or length > 8:
        raise ValueError("OTP length must be between 6 and 8 digits.")
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def hash_otp_code(*, code: str, salt: str, secret: str) -> str:
    """Compute keyed HMAC-SHA256 digest of (salt:code) — never stores plaintext OTP."""
    msg = f"{salt}:{code.strip()}".encode()
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_otp_digest(*, code: str, salt: str, expected_hash: str, secret: str) -> bool:
    """Constant-time verification of numeric OTP against stored HMAC-SHA256 digest."""
    computed = hash_otp_code(code=code, salt=salt, secret=secret)
    return hmac.compare_digest(computed, expected_hash)


def get_brevo_otp_status(settings: Settings | None = None) -> OtpStatusResponse:
    cfg = settings or get_settings()
    configured = is_brevo_configured(cfg)
    raw_sender = (cfg.brevo_sender_email or "").strip()
    sender_ok = bool(raw_sender and "@" in raw_sender)
    return OtpStatusResponse(
        provider="brevo",
        configured=configured,
        sender_configured=sender_ok,
        otp_length=cfg.otp_code_length,
        otp_ttl_minutes=cfg.otp_ttl_minutes,
        resend_cooldown_seconds=cfg.otp_resend_cooldown_seconds,
        max_attempts=cfg.otp_max_attempts,
    )


def request_email_otp(
    session: Session,
    *,
    email: str,
    purpose: OtpPurpose = "login",
    ip_address: str | None = None,
    user_agent: str | None = None,
    dispatcher: AuthEmailDispatcher | None = None,
    settings: Settings | None = None,
) -> OtpRequestResponse:
    """Create and send a single-use numeric OTP via Brevo with rate limiting & cooldown."""
    cfg = settings or get_settings()
    mail = dispatcher or get_auth_email_dispatcher()
    enforce_ip_rate_limit(
        f"otp_request_{purpose}",
        ip_address or "unknown",
        max_attempts=cfg.otp_rate_limit_max_requests,
        window_seconds=cfg.otp_rate_limit_window_seconds,
    )

    if cfg.environment == "production" and not is_brevo_configured(cfg):
        raise AppError(
            code="BREVO_NOT_CONFIGURED",
            message="Email delivery provider (Brevo) is not configured.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    norm_email = normalize_email(email)
    now = _utc_now()
    user = session.scalar(select(User).where(User.normalized_email == norm_email))

    # Enumeration-safe: never leak whether an account exists, is inactive, or suspended.
    if user is None or not user.is_active or user.is_suspended:
        return OtpRequestResponse(
            message=GENERIC_OTP_REQUEST_MESSAGE,
            delivery_status="suppressed",
            expires_in_seconds=cfg.otp_ttl_minutes * 60,
            resend_after_seconds=cfg.otp_resend_cooldown_seconds,
        )

    # Enforce per-user resend cooldown for active OTPs
    latest = session.scalar(
        select(EmailOTPCode)
        .where(
            EmailOTPCode.user_id == user.id,
            EmailOTPCode.purpose == purpose,
            EmailOTPCode.consumed_at.is_(None),
            EmailOTPCode.invalidated_at.is_(None),
        )
        .order_by(desc(EmailOTPCode.created_at))
        .limit(1)
    )
    if latest is not None:
        elapsed = (now - latest.created_at).total_seconds()
        if elapsed < cfg.otp_resend_cooldown_seconds:
            wait = int(cfg.otp_resend_cooldown_seconds - elapsed) + 1
            raise AppError(
                code="OTP_COOLDOWN",
                message=f"Please wait {wait} seconds before requesting a new code.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )

    # Invalidate any previously issued unconsumed OTPs for same user + purpose
    session.execute(
        update(EmailOTPCode)
        .where(
            EmailOTPCode.user_id == user.id,
            EmailOTPCode.purpose == purpose,
            EmailOTPCode.consumed_at.is_(None),
            EmailOTPCode.invalidated_at.is_(None),
        )
        .values(invalidated_at=now)
    )

    raw_otp = generate_numeric_otp(cfg.otp_code_length)
    salt = secrets.token_hex(16)
    secret = cfg.secret_key.get_secret_value()
    otp_row = EmailOTPCode(
        user_id=user.id,
        email=norm_email,
        purpose=purpose,
        code_hash=hash_otp_code(code=raw_otp, salt=salt, secret=secret),
        salt=salt,
        attempts=0,
        max_attempts=cfg.otp_max_attempts,
        provider="brevo",
        ip_address=_safe_ip(ip_address),
        user_agent=(user_agent or "").strip()[:512] or None,
        expires_at=now + timedelta(minutes=cfg.otp_ttl_minutes),
    )
    session.add(otp_row)
    session.flush()

    dispatch_result = mail.send_otp_code(
        to_email=user.email,
        otp_code=raw_otp,
        purpose=purpose,
        expires_minutes=cfg.otp_ttl_minutes,
    )
    otp_row.provider = dispatch_result.provider
    otp_row.provider_message_id = dispatch_result.message_id
    session.commit()

    if not dispatch_result.delivered:
        return OtpRequestResponse(
            message=(
                "Brevo is not configured yet (set BREVO_API_KEY and BREVO_SENDER_EMAIL in .env "
                "to send live OTP emails)."
            ),
            delivery_status="unconfigured",
            expires_in_seconds=cfg.otp_ttl_minutes * 60,
            resend_after_seconds=cfg.otp_resend_cooldown_seconds,
        )

    return OtpRequestResponse(
        message=GENERIC_OTP_REQUEST_MESSAGE,
        delivery_status="sent",
        expires_in_seconds=cfg.otp_ttl_minutes * 60,
        resend_after_seconds=cfg.otp_resend_cooldown_seconds,
    )


def verify_email_otp(
    session: Session,
    *,
    payload: OtpVerifyPayload,
    ip_address: str | None = None,
    user_agent: str | None = None,
    settings: Settings | None = None,
) -> tuple[OtpVerifyResponse, str | None]:
    """Verify single-use HMAC-hashed OTP atomically and perform requested auth action."""
    cfg = settings or get_settings()
    norm_email = normalize_email(str(payload.email))
    now = _utc_now()

    user = session.scalar(select(User).where(User.normalized_email == norm_email))
    if user is None or not user.is_active or user.is_suspended:
        raise AppError(
            code="OTP_INVALID",
            message="The verification code is invalid or expired.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    otp_row = session.scalar(
        select(EmailOTPCode)
        .where(
            EmailOTPCode.user_id == user.id,
            EmailOTPCode.purpose == payload.purpose,
            EmailOTPCode.consumed_at.is_(None),
            EmailOTPCode.invalidated_at.is_(None),
        )
        .order_by(desc(EmailOTPCode.created_at))
        .limit(1)
        .with_for_update()
    )
    if otp_row is None or otp_row.expires_at <= now:
        raise AppError(
            code="OTP_INVALID",
            message="The verification code is invalid or expired.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if otp_row.attempts >= otp_row.max_attempts:
        otp_row.invalidated_at = now
        session.commit()
        raise AppError(
            code="OTP_MAX_ATTEMPTS",
            message="Too many invalid attempts. Please request a new verification code.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    ok = verify_otp_digest(
        code=payload.code,
        salt=otp_row.salt,
        expected_hash=otp_row.code_hash,
        secret=cfg.secret_key.get_secret_value(),
    )
    if not ok:
        otp_row.attempts += 1
        if otp_row.attempts >= otp_row.max_attempts:
            otp_row.invalidated_at = now
        session.commit()
        remaining = max(0, otp_row.max_attempts - otp_row.attempts)
        raise AppError(
            code="OTP_INVALID",
            message=f"Invalid verification code. {remaining} attempts remaining.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    # Mark single-use OTP consumed and prove email ownership
    otp_row.consumed_at = now
    user.email_verified = True

    if payload.purpose == "verify_email":
        session.commit()
        logger.info("otp_email_verified", user_id=str(user.id))
        return (
            OtpVerifyResponse(
                verified=True,
                purpose="verify_email",
                message="Email address verified successfully.",
            ),
            None,
        )

    if payload.purpose == "password_reset":
        raw_reset = generate_opaque_token(32)
        session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(raw_reset),
                expires_at=now + timedelta(minutes=cfg.password_reset_ttl_minutes),
            )
        )
        session.commit()
        logger.info("otp_password_reset_issued", user_id=str(user.id))
        return (
            OtpVerifyResponse(
                verified=True,
                purpose="password_reset",
                message="OTP verified. Use the issued reset token to set a new password.",
                reset_token=raw_reset,
            ),
            None,
        )

    # purpose == "login": issue real JWT access token + rotating HttpOnly refresh token
    session.add(
        LoginHistory(
            user_id=user.id,
            ip_address=_safe_ip(ip_address),
            user_agent=(user_agent or "").strip()[:512] or None,
            status="success",
        )
    )
    tokens, raw_refresh = _issue_session_and_tokens(
        session,
        user=user,
        ip_address=ip_address,
        user_agent=user_agent,
        device_name=payload.device_name,
        device_type=payload.device_type,
        mfa_verified=True,
    )
    session.commit()
    logger.info("otp_login_success", user_id=str(user.id))
    return (
        OtpVerifyResponse(
            verified=True,
            purpose="login",
            message="Signed in successfully via email OTP.",
            auth=tokens,
        ),
        raw_refresh,
    )
