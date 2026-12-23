"""Authentication, session lifecycle, token rotation, MFA, and user profile services."""

from __future__ import annotations

import ipaddress
import uuid
from datetime import UTC, datetime, timedelta

import pyotp
from fastapi import status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dispatcher import AuthEmailDispatcher, get_auth_email_dispatcher
from app.auth.models import (
    EmailVerification,
    LoginHistory,
    PasswordResetToken,
    RefreshToken,
    User,
    UserDevice,
    UserMFA,
    UserSession,
)
from app.auth.rate_limit import (
    check_account_lockout,
    clear_failed_logins,
    enforce_ip_rate_limit,
    record_failed_login,
)
from app.auth.schemas import (
    AuthTokenResponse,
    LoginRequest,
    MfaEnrollResponse,
    RegisterRequest,
    SessionResponse,
    UpdateUserRequest,
    UserResponse,
)
from app.auth.security import (
    create_access_token,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    generate_opaque_token,
    hash_password,
    hash_token,
    needs_password_rehash,
    normalize_email,
    verify_dummy_password,
    verify_password,
)
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.database.tenant_context import clear_user_context, set_user_context
from app.tenants.models import Tenant, TenantUser

logger = get_logger("app.auth.service")

GENERIC_FORGOT_PASSWORD_MESSAGE = (
    "If an active account matches that email address, password reset instructions have been sent."  # noqa: S105
)


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _safe_ip(raw_ip: str | None) -> str | None:
    if not raw_ip:
        return None
    candidate = raw_ip.strip()
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _safe_user_agent(user_agent: str | None) -> str | None:
    if not user_agent:
        return None
    return user_agent.strip()[:512] or None


def _record_login_attempt(
    session: Session,
    *,
    user_id: uuid.UUID | None,
    ip_address: str | None,
    user_agent: str | None,
    attempt_status: str,
) -> None:
    session.add(
        LoginHistory(
            user_id=user_id,
            ip_address=_safe_ip(ip_address),
            user_agent=_safe_user_agent(user_agent),
            status=attempt_status,
        )
    )


def _issue_session_and_tokens(
    session: Session,
    *,
    user: User,
    ip_address: str | None,
    user_agent: str | None,
    device_name: str | None,
    device_type: str,
    mfa_verified: bool,
) -> tuple[AuthTokenResponse, str]:
    settings = get_settings()
    now = _utc_now()

    device = UserDevice(
        user_id=user.id,
        device_name=(device_name or "Unnamed device").strip()[:200] or "Unnamed device",
        device_type=device_type,
        last_seen_at=now,
        trusted_status="untrusted",
    )
    session.add(device)
    session.flush()

    session_identifier = generate_opaque_token(32)
    refresh_expires_at = now + timedelta(days=settings.refresh_token_ttl_days)
    user_session = UserSession(
        user_id=user.id,
        device_id=device.id,
        session_identifier=session_identifier,
        active_tenant_id=None,
        ip_address=_safe_ip(ip_address),
        user_agent=_safe_user_agent(user_agent),
        last_activity_at=now,
        expires_at=refresh_expires_at,
    )
    session.add(user_session)
    session.flush()

    raw_refresh = generate_opaque_token(48)
    family_id = uuid.uuid4()
    session.add(
        RefreshToken(
            user_id=user.id,
            session_id=user_session.id,
            token_hash=hash_token(raw_refresh),
            token_family_id=family_id,
            expires_at=refresh_expires_at,
        )
    )

    access_token, expires_in = create_access_token(
        user_id=user.id,
        session_identifier=session_identifier,
        active_tenant_id=None,
        mfa_verified=mfa_verified,
        settings=settings,
        now=now,
    )

    response = AuthTokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        active_tenant_id=None,
        user=UserResponse.model_validate(user),
    )
    return response, raw_refresh


def register_user(
    session: Session,
    payload: RegisterRequest,
    *,
    dispatcher: AuthEmailDispatcher | None = None,
) -> User:
    settings = get_settings()
    mail = dispatcher or get_auth_email_dispatcher()
    norm_email = normalize_email(str(payload.email))

    existing = session.execute(
        select(User.id).where(User.normalized_email == norm_email)
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            code="EMAIL_ALREADY_REGISTERED",
            message="An account with this email address already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )

    user = User(
        full_name=payload.full_name,
        email=str(payload.email).strip(),
        normalized_email=norm_email,
        phone=payload.phone,
        password_hash=hash_password(payload.password, settings),
        email_verified=False,
        phone_verified=False,
        is_active=True,
        is_suspended=False,
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            code="DUPLICATE_ACCOUNT",
            message="An account with this email or phone already exists.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc

    raw_verify_token = generate_opaque_token(32)
    session.add(
        EmailVerification(
            user_id=user.id,
            token_hash=hash_token(raw_verify_token),
            expires_at=_utc_now() + timedelta(hours=settings.email_verification_ttl_hours),
        )
    )
    session.flush()
    session.refresh(user)
    session.commit()

    mail.send_email_verification(to_email=user.email, raw_token=raw_verify_token)
    logger.info("user_registered", user_id=str(user.id))
    return user


def verify_email_token(session: Session, raw_token: str) -> None:
    token_digest = hash_token(raw_token)
    now = _utc_now()
    record = session.execute(
        select(EmailVerification)
        .where(EmailVerification.token_hash == token_digest)
        .with_for_update()
    ).scalar_one_or_none()

    if record is None or record.verified_at is not None or record.expires_at <= now:
        raise AppError(
            code="INVALID_VERIFICATION_TOKEN",
            message="Email verification token is invalid or expired.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    user = session.get(User, record.user_id)
    if user is None:
        raise AppError(
            code="INVALID_VERIFICATION_TOKEN",
            message="Email verification token is invalid or expired.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    record.verified_at = now
    user.email_verified = True
    session.commit()
    logger.info("user_email_verified", user_id=str(user.id))


def login_user(
    session: Session,
    payload: LoginRequest,
    *,
    ip_address: str | None,
    user_agent: str | None,
) -> tuple[AuthTokenResponse, str]:
    settings = get_settings()
    enforce_ip_rate_limit(
        "login",
        ip_address or "unknown",
        max_attempts=settings.login_rate_limit_max_attempts,
        window_seconds=settings.login_rate_limit_window_seconds,
    )

    norm_email = normalize_email(str(payload.email))
    user = session.execute(
        select(User).where(User.normalized_email == norm_email)
    ).scalar_one_or_none()

    if check_account_lockout(norm_email):
        _record_login_attempt(
            session,
            user_id=user.id if user else None,
            ip_address=ip_address,
            user_agent=user_agent,
            attempt_status="rate_limited",
        )
        session.commit()
        raise AppError(
            code="ACCOUNT_LOCKED",
            message="Too many failed login attempts. Please try again later.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    if user is None:
        verify_dummy_password(payload.password, settings)
        record_failed_login(norm_email)
        _record_login_attempt(
            session,
            user_id=None,
            ip_address=ip_address,
            user_agent=user_agent,
            attempt_status="failed_credentials",
        )
        session.commit()
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    if not verify_password(payload.password, user.password_hash, settings):
        record_failed_login(norm_email)
        _record_login_attempt(
            session,
            user_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            attempt_status="failed_credentials",
        )
        session.commit()
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    if user.is_suspended:
        _record_login_attempt(
            session,
            user_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            attempt_status="account_suspended",
        )
        session.commit()
        raise AppError(
            code="ACCOUNT_SUSPENDED",
            message="This account has been suspended.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if not user.is_active:
        _record_login_attempt(
            session,
            user_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            attempt_status="account_inactive",
        )
        session.commit()
        raise AppError(
            code="ACCOUNT_INACTIVE",
            message="This account is inactive.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if settings.require_verified_email_for_login and not user.email_verified:
        _record_login_attempt(
            session,
            user_id=user.id,
            ip_address=ip_address,
            user_agent=user_agent,
            attempt_status="email_unverified",
        )
        session.commit()
        raise AppError(
            code="EMAIL_NOT_VERIFIED",
            message="Please verify your email address before signing in.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    mfa_verified = False
    mfa_record = session.execute(
        select(UserMFA).where(
            UserMFA.user_id == user.id,
            UserMFA.method == "totp",
            UserMFA.enabled.is_(True),
        )
    ).scalar_one_or_none()

    if mfa_record is not None:
        if not payload.totp_code:
            _record_login_attempt(
                session,
                user_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                attempt_status="mfa_required",
            )
            session.commit()
            raise AppError(
                code="MFA_REQUIRED",
                message="A valid multi-factor authentication code is required.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        secret = decrypt_mfa_secret(mfa_record.encrypted_secret, settings)
        if not pyotp.TOTP(secret).verify(payload.totp_code.strip(), valid_window=1):
            record_failed_login(norm_email)
            _record_login_attempt(
                session,
                user_id=user.id,
                ip_address=ip_address,
                user_agent=user_agent,
                attempt_status="mfa_required",
            )
            session.commit()
            raise AppError(
                code="INVALID_MFA_CODE",
                message="Invalid multi-factor authentication code.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        mfa_verified = True

    if needs_password_rehash(user.password_hash, settings):
        user.password_hash = hash_password(payload.password, settings)

    clear_failed_logins(norm_email)
    _record_login_attempt(
        session,
        user_id=user.id,
        ip_address=ip_address,
        user_agent=user_agent,
        attempt_status="success",
    )
    response, raw_refresh = _issue_session_and_tokens(
        session,
        user=user,
        ip_address=ip_address,
        user_agent=user_agent,
        device_name=payload.device_name,
        device_type=payload.device_type,
        mfa_verified=mfa_verified,
    )
    session.commit()
    logger.info("user_logged_in", user_id=str(user.id), mfa_verified=mfa_verified)
    return response, raw_refresh


def _revoke_token_family(
    session: Session, *, token_family_id: uuid.UUID, session_id: uuid.UUID, now: datetime
) -> None:
    session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.token_family_id == token_family_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    session.execute(
        update(UserSession)
        .where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def refresh_access_token(
    session: Session,
    raw_refresh_token: str,
) -> tuple[AuthTokenResponse, str]:
    """Atomically rotate a refresh token and detect token reuse across families."""
    settings = get_settings()
    now = _utc_now()
    token_digest = hash_token(raw_refresh_token)

    token_row = session.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_digest).with_for_update()
    ).scalar_one_or_none()

    if token_row is None:
        raise AppError(
            code="INVALID_REFRESH_TOKEN",
            message="Refresh token is invalid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    # Refresh-token reuse detection: any revoked or replaced token revokes the entire family.
    if token_row.revoked_at is not None or token_row.replaced_by_id is not None:
        _revoke_token_family(
            session,
            token_family_id=token_row.token_family_id,
            session_id=token_row.session_id,
            now=now,
        )
        session.commit()
        logger.warning(
            "refresh_token_reuse_detected",
            user_id=str(token_row.user_id),
            token_family_id=str(token_row.token_family_id),
        )
        raise AppError(
            code="REFRESH_TOKEN_REUSED",
            message="Refresh token reuse detected. Session has been revoked.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    if token_row.expires_at <= now:
        _revoke_token_family(
            session,
            token_family_id=token_row.token_family_id,
            session_id=token_row.session_id,
            now=now,
        )
        session.commit()
        raise AppError(
            code="REFRESH_TOKEN_EXPIRED",
            message="Refresh token has expired.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    user_session = session.get(UserSession, token_row.session_id)
    if (
        user_session is None
        or user_session.revoked_at is not None
        or user_session.expires_at <= now
    ):
        _revoke_token_family(
            session,
            token_family_id=token_row.token_family_id,
            session_id=token_row.session_id,
            now=now,
        )
        session.commit()
        raise AppError(
            code="SESSION_REVOKED",
            message="Session is no longer active.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    user = session.get(User, token_row.user_id)
    if user is None or not user.is_active or user.is_suspended:
        _revoke_token_family(
            session,
            token_family_id=token_row.token_family_id,
            session_id=token_row.session_id,
            now=now,
        )
        session.commit()
        raise AppError(
            code="ACCOUNT_DISABLED",
            message="This account cannot refresh sessions.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    # Re-validate active workspace membership and tenant status before carrying tid forward.
    active_tenant_id = user_session.active_tenant_id
    if active_tenant_id is not None:
        set_user_context(session, user.id)
        try:
            still_valid = session.execute(
                select(Tenant.id)
                .join(TenantUser, TenantUser.tenant_id == Tenant.id)
                .where(
                    Tenant.id == active_tenant_id,
                    Tenant.status == "active",
                    TenantUser.user_id == user.id,
                    TenantUser.membership_status == "active",
                )
            ).scalar_one_or_none()
        finally:
            clear_user_context(session)
        if still_valid is None:
            active_tenant_id = None
            user_session.active_tenant_id = None

    new_raw_refresh = generate_opaque_token(48)
    new_token_row = RefreshToken(
        user_id=user.id,
        session_id=user_session.id,
        token_hash=hash_token(new_raw_refresh),
        token_family_id=token_row.token_family_id,
        expires_at=now + timedelta(days=settings.refresh_token_ttl_days),
    )
    session.add(new_token_row)
    session.flush()

    token_row.revoked_at = now
    token_row.replaced_by_id = new_token_row.id
    user_session.last_activity_at = now
    user_session.expires_at = new_token_row.expires_at

    mfa_enabled = (
        session.execute(
            select(UserMFA.id).where(
                UserMFA.user_id == user.id,
                UserMFA.method == "totp",
                UserMFA.enabled.is_(True),
            )
        ).scalar_one_or_none()
        is not None
    )

    access_token, expires_in = create_access_token(
        user_id=user.id,
        session_identifier=user_session.session_identifier,
        active_tenant_id=active_tenant_id,
        mfa_verified=mfa_enabled,
        settings=settings,
        now=now,
    )
    session.commit()

    response = AuthTokenResponse(
        access_token=access_token,
        refresh_token=new_raw_refresh,
        expires_in=expires_in,
        active_tenant_id=active_tenant_id,
        user=UserResponse.model_validate(user),
    )
    return response, new_raw_refresh


def logout_session(
    session: Session,
    *,
    raw_refresh_token: str | None = None,
    session_id: uuid.UUID | None = None,
) -> None:
    now = _utc_now()
    if raw_refresh_token:
        digest = hash_token(raw_refresh_token)
        token_row = session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == digest)
        ).scalar_one_or_none()
        if token_row is not None:
            _revoke_token_family(
                session,
                token_family_id=token_row.token_family_id,
                session_id=token_row.session_id,
                now=now,
            )

    if session_id is not None:
        session.execute(
            update(RefreshToken)
            .where(RefreshToken.session_id == session_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        session.execute(
            update(UserSession)
            .where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
    session.commit()


def revoke_all_user_sessions(session: Session, user_id: uuid.UUID) -> None:
    now = _utc_now()
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    session.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def request_password_reset(
    session: Session,
    email: str,
    *,
    ip_address: str | None,
    dispatcher: AuthEmailDispatcher | None = None,
) -> str:
    """Create single-use hashed reset token without leaking account existence."""
    settings = get_settings()
    enforce_ip_rate_limit(
        "forgot_password",
        ip_address or "unknown",
        max_attempts=settings.forgot_password_rate_limit_max_attempts,
        window_seconds=settings.login_rate_limit_window_seconds,
    )
    mail = dispatcher or get_auth_email_dispatcher()
    norm_email = normalize_email(email)

    user = session.execute(
        select(User).where(
            User.normalized_email == norm_email,
            User.is_active.is_(True),
            User.is_suspended.is_(False),
        )
    ).scalar_one_or_none()

    if user is not None:
        raw_token = generate_opaque_token(32)
        session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=_utc_now() + timedelta(minutes=settings.password_reset_ttl_minutes),
            )
        )
        session.commit()
        mail.send_password_reset(to_email=user.email, raw_token=raw_token)
        logger.info("password_reset_requested", user_id=str(user.id))

    return GENERIC_FORGOT_PASSWORD_MESSAGE


def reset_password(session: Session, *, raw_token: str, new_password: str) -> None:
    settings = get_settings()
    now = _utc_now()
    digest = hash_token(raw_token)

    reset_row = session.execute(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == digest).with_for_update()
    ).scalar_one_or_none()

    if reset_row is None or reset_row.used_at is not None or reset_row.expires_at <= now:
        raise AppError(
            code="INVALID_RESET_TOKEN",
            message="Password reset token is invalid or expired.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    user = session.get(User, reset_row.user_id)
    if user is None or not user.is_active:
        raise AppError(
            code="INVALID_RESET_TOKEN",
            message="Password reset token is invalid or expired.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    user.password_hash = hash_password(new_password, settings)
    reset_row.used_at = now
    session.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.id != reset_row.id,
        )
        .values(used_at=now)
    )
    revoke_all_user_sessions(session, user.id)
    clear_failed_logins(user.normalized_email)
    session.commit()
    logger.info("password_reset_completed", user_id=str(user.id))


def enroll_totp_mfa(session: Session, user: User) -> MfaEnrollResponse:
    settings = get_settings()
    existing = session.execute(
        select(UserMFA).where(UserMFA.user_id == user.id, UserMFA.method == "totp")
    ).scalar_one_or_none()

    if existing is not None and existing.enabled:
        raise AppError(
            code="MFA_ALREADY_ENABLED",
            message="TOTP multi-factor authentication is already enabled.",
            status_code=status.HTTP_409_CONFLICT,
        )

    secret = pyotp.random_base32()
    encrypted = encrypt_mfa_secret(secret, settings)

    if existing is None:
        existing = UserMFA(
            user_id=user.id,
            method="totp",
            encrypted_secret=encrypted,
            enabled=False,
        )
        session.add(existing)
    else:
        existing.encrypted_secret = encrypted
        existing.enabled = False
        existing.verified_at = None

    session.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=settings.app_name)
    return MfaEnrollResponse(method="totp", secret=secret, provisioning_uri=uri)


def verify_and_enable_totp_mfa(session: Session, user: User, code: str) -> None:
    settings = get_settings()
    record = session.execute(
        select(UserMFA).where(UserMFA.user_id == user.id, UserMFA.method == "totp")
    ).scalar_one_or_none()
    if record is None:
        raise AppError(
            code="MFA_NOT_ENROLLED",
            message="Enroll MFA before verifying a code.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    secret = decrypt_mfa_secret(record.encrypted_secret, settings)
    if not pyotp.TOTP(secret).verify(code.strip(), valid_window=1):
        raise AppError(
            code="INVALID_MFA_CODE",
            message="Invalid multi-factor authentication code.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    record.enabled = True
    record.verified_at = _utc_now()
    session.commit()


def disable_totp_mfa(session: Session, user: User, *, current_password: str, code: str) -> None:
    settings = get_settings()
    if not verify_password(current_password, user.password_hash, settings):
        raise AppError(
            code="INVALID_CREDENTIALS",
            message="Current password is incorrect.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    record = session.execute(
        select(UserMFA).where(
            UserMFA.user_id == user.id, UserMFA.method == "totp", UserMFA.enabled.is_(True)
        )
    ).scalar_one_or_none()
    if record is None:
        raise AppError(
            code="MFA_NOT_ENABLED",
            message="TOTP MFA is not currently enabled.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    secret = decrypt_mfa_secret(record.encrypted_secret, settings)
    if not pyotp.TOTP(secret).verify(code.strip(), valid_window=1):
        raise AppError(
            code="INVALID_MFA_CODE",
            message="Invalid multi-factor authentication code.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    record.enabled = False
    record.verified_at = None
    session.commit()


def update_user_profile(session: Session, user: User, payload: UpdateUserRequest) -> User:
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if "phone" in payload.model_fields_set:
        user.phone = payload.phone
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            code="PHONE_ALREADY_IN_USE",
            message="Phone number is already linked to another account.",
            status_code=status.HTTP_409_CONFLICT,
        ) from exc
    session.refresh(user)
    return user


def list_user_sessions(
    session: Session, user_id: uuid.UUID, *, current_session_id: uuid.UUID
) -> list[SessionResponse]:
    rows = (
        session.execute(
            select(UserSession)
            .where(UserSession.user_id == user_id)
            .order_by(UserSession.created_at.desc())
            .limit(100)
        )
        .scalars()
        .all()
    )
    return [
        SessionResponse(
            id=row.id,
            device_id=row.device_id,
            active_tenant_id=row.active_tenant_id,
            ip_address=str(row.ip_address) if row.ip_address else None,
            user_agent=row.user_agent,
            created_at=row.created_at,
            last_activity_at=row.last_activity_at,
            expires_at=row.expires_at,
            revoked_at=row.revoked_at,
            is_current=row.id == current_session_id,
        )
        for row in rows
    ]


def revoke_user_session(
    session: Session, *, user_id: uuid.UUID, target_session_id: uuid.UUID
) -> None:
    target = session.execute(
        select(UserSession).where(
            UserSession.id == target_session_id,
            UserSession.user_id == user_id,
        )
    ).scalar_one_or_none()
    if target is None:
        raise AppError(
            code="SESSION_NOT_FOUND",
            message="Session was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    now = _utc_now()
    target.revoked_at = now
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.session_id == target.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    session.commit()


def list_user_devices(session: Session, user_id: uuid.UUID) -> list[UserDevice]:
    return list(
        session.execute(
            select(UserDevice)
            .where(UserDevice.user_id == user_id)
            .order_by(UserDevice.last_seen_at.desc())
            .limit(100)
        )
        .scalars()
        .all()
    )


def list_login_history(
    session: Session, user_id: uuid.UUID, *, limit: int = 50, offset: int = 0
) -> list[LoginHistory]:
    return list(
        session.execute(
            select(LoginHistory)
            .where(LoginHistory.user_id == user_id)
            .order_by(LoginHistory.attempted_at.desc())
            .offset(offset)
            .limit(limit)
        )
        .scalars()
        .all()
    )


def suspend_user_account(session: Session, user_id: uuid.UUID) -> None:
    """Suspend account and immediately revoke all active sessions (used by admin/security ops)."""
    user = session.get(User, user_id)
    if user is None:
        raise AppError(code="USER_NOT_FOUND", message="User not found.", status_code=404)
    user.is_suspended = True
    revoke_all_user_sessions(session, user.id)
    session.commit()


def recover_user_account(session: Session, user_id: uuid.UUID) -> None:
    """Restore a suspended/inactive account (used by authorized recovery/admin workflows)."""
    user = session.get(User, user_id)
    if user is None:
        raise AppError(code="USER_NOT_FOUND", message="User not found.", status_code=404)
    user.is_suspended = False
    user.is_active = True
    session.commit()
