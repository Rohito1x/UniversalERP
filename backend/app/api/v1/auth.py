"""Authentication REST API routes under /api/v1/auth."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    AuthenticatedContext,
    get_client_ip,
    get_current_auth,
    get_optional_auth,
    validate_cookie_origin,
)
from app.auth.schemas import (
    AuthTokenResponse,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    MfaDisableRequest,
    MfaEnrollResponse,
    MfaVerifyRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UserResponse,
    VerifyEmailRequest,
)
from app.auth.service import (
    disable_totp_mfa,
    enroll_totp_mfa,
    login_user,
    logout_session,
    refresh_access_token,
    register_user,
    request_password_reset,
    reset_password,
    verify_and_enable_totp_mfa,
    verify_email_token,
)
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.database.session import get_db

router = APIRouter(prefix="/auth", tags=["Authentication"])

REFRESH_COOKIE_NAME = "erp_refresh_token"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, raw_refresh_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=raw_refresh_token,
        max_age=settings.refresh_token_ttl_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        domain=settings.cookie_domain,
        path=REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        domain=settings.cookie_domain,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
    )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
def register(
    payload: RegisterRequest,
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    user = register_user(db, payload)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Authenticate user and issue tokens",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> AuthTokenResponse:
    tokens, raw_refresh = login_user(
        db,
        payload,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
    )
    _set_refresh_cookie(response, raw_refresh)
    return tokens


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    summary="Rotate refresh token and issue a new access token",
)
def refresh(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    payload: RefreshRequest | None = None,
) -> AuthTokenResponse:
    raw_token = payload.refresh_token if payload and payload.refresh_token else None
    used_cookie = False
    if raw_token is None:
        raw_token = request.cookies.get(REFRESH_COOKIE_NAME)
        used_cookie = raw_token is not None

    if used_cookie:
        validate_cookie_origin(request)

    if not raw_token:
        raise AppError(
            code="REFRESH_TOKEN_REQUIRED",
            message="Refresh token was not provided.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        tokens, new_raw_refresh = refresh_access_token(db, raw_token)
    except AppError:
        _clear_refresh_cookie(response)
        raise

    _set_refresh_cookie(response, new_raw_refresh)
    return tokens


@router.post(
    "/logout",
    response_model=MessageResponse,
    summary="Revoke current session and refresh token family",
)
def logout(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    auth: Annotated[AuthenticatedContext | None, Depends(get_optional_auth)],
    payload: LogoutRequest | None = None,
) -> MessageResponse:
    raw_token = payload.refresh_token if payload and payload.refresh_token else None
    if raw_token is None:
        cookie_token = request.cookies.get(REFRESH_COOKIE_NAME)
        if cookie_token:
            validate_cookie_origin(request)
            raw_token = cookie_token

    logout_session(
        db,
        raw_refresh_token=raw_token,
        session_id=auth.session.id if auth is not None else None,
    )
    _clear_refresh_cookie(response)
    return MessageResponse(message="Signed out successfully.")


@router.post(
    "/forgot-password",
    response_model=MessageResponse,
    summary="Request password reset (enumeration-safe)",
)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    msg = request_password_reset(
        db,
        str(payload.email),
        ip_address=get_client_ip(request),
    )
    return MessageResponse(message=msg)


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    summary="Reset password using a single-use token and revoke all sessions",
)
def reset_password_endpoint(
    payload: ResetPasswordRequest,
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    reset_password(db, raw_token=payload.token, new_password=payload.new_password)
    return MessageResponse(message="Password has been reset successfully.")


@router.post(
    "/verify-email",
    response_model=MessageResponse,
    summary="Verify email address using a single-use token",
)
def verify_email(
    payload: VerifyEmailRequest,
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    verify_email_token(db, payload.token)
    return MessageResponse(message="Email verified successfully.")


@router.post(
    "/mfa/enroll",
    response_model=MfaEnrollResponse,
    summary="Enroll TOTP multi-factor authentication (foundation)",
)
def mfa_enroll(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> MfaEnrollResponse:
    return enroll_totp_mfa(db, auth.user)


@router.post(
    "/mfa/verify",
    response_model=MessageResponse,
    summary="Verify TOTP code and enable MFA",
)
def mfa_verify(
    payload: MfaVerifyRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    verify_and_enable_totp_mfa(db, auth.user, payload.code)
    return MessageResponse(message="Multi-factor authentication enabled.")


@router.post(
    "/mfa/disable",
    response_model=MessageResponse,
    summary="Disable TOTP MFA after password and code confirmation",
)
def mfa_disable(
    payload: MfaDisableRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    disable_totp_mfa(
        db,
        auth.user,
        current_password=payload.current_password,
        code=payload.code,
    )
    return MessageResponse(message="Multi-factor authentication disabled.")


# --- Brevo Email OTP Authentication ---
from app.auth.otp_service import (  # noqa: E402
    OtpRequestPayload,
    OtpRequestResponse,
    OtpStatusResponse,
    OtpVerifyPayload,
    OtpVerifyResponse,
    get_brevo_otp_status,
    request_email_otp,
    verify_email_otp,
)


@router.get(
    "/otp/status",
    response_model=OtpStatusResponse,
    summary="Return non-secret Brevo Email OTP configuration status",
)
def otp_status() -> OtpStatusResponse:
    return get_brevo_otp_status()


@router.post(
    "/otp/request",
    response_model=OtpRequestResponse,
    summary="Request a single-use numeric email OTP delivered via Brevo",
)
def otp_request(
    payload: OtpRequestPayload,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> OtpRequestResponse:
    return request_email_otp(
        db,
        email=str(payload.email),
        purpose=payload.purpose,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
    )


@router.post(
    "/otp/verify",
    response_model=OtpVerifyResponse,
    summary="Verify a Brevo email OTP for sign-in, email verification, or password reset",
)
def otp_verify(
    payload: OtpVerifyPayload,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> OtpVerifyResponse:
    result, raw_refresh = verify_email_otp(
        db,
        payload=payload,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
    )
    if raw_refresh is not None:
        _set_refresh_cookie(response, raw_refresh)
    return result
