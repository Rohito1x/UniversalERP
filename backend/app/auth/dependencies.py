"""FastAPI authentication and CSRF dependencies for protected endpoints."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User, UserSession
from app.auth.security import InvalidAccessTokenError, decode_access_token
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.database.session import get_db

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class AuthenticatedContext:
    user: User
    session: UserSession
    active_tenant_id: uuid.UUID | None
    mfa_verified: bool
    token_jti: str


def get_client_ip(request: Request) -> str | None:
    """Extract client IP safely (only trust peer host unless proxy headers are terminated)."""
    if request.client and request.client.host:
        return request.client.host
    return None


def validate_cookie_origin(request: Request) -> None:
    """Basic Origin check defending cookie-authenticated auth endpoints against CSRF."""
    origin = request.headers.get("Origin")
    if not origin:
        return
    allowed = set(get_settings().cors_origin_list)
    if origin not in allowed:
        raise AppError(
            code="CSRF_ORIGIN_REJECTED",
            message="Request origin is not permitted.",
            status_code=status.HTTP_403_FORBIDDEN,
        )


def get_current_auth(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthenticatedContext:
    """Validate Bearer JWT, server-side session state, and active user status."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            code="UNAUTHORIZED",
            message="Authentication credentials were not provided.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        claims = decode_access_token(credentials.credentials)
    except InvalidAccessTokenError as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Access token is invalid or expired.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    now = datetime.now(tz=UTC)
    user_session = db.execute(
        select(UserSession).where(
            UserSession.session_identifier == claims.session_identifier,
            UserSession.user_id == claims.user_id,
        )
    ).scalar_one_or_none()

    if (
        user_session is None
        or user_session.revoked_at is not None
        or user_session.expires_at <= now
    ):
        raise AppError(
            code="SESSION_REVOKED",
            message="Session has been revoked or expired.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    user = db.get(User, claims.user_id)
    if user is None:
        raise AppError(
            code="UNAUTHORIZED",
            message="Authentication credentials are no longer valid.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    if user.is_suspended:
        raise AppError(
            code="ACCOUNT_SUSPENDED",
            message="This account has been suspended.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if not user.is_active:
        raise AppError(
            code="ACCOUNT_INACTIVE",
            message="This account is inactive.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    # Touch last activity only inside the authenticated request lifecycle; callers commit if needed.
    return AuthenticatedContext(
        user=user,
        session=user_session,
        active_tenant_id=user_session.active_tenant_id,
        mfa_verified=claims.mfa_verified,
        token_jti=claims.jti,
    )


def get_optional_auth(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthenticatedContext | None:
    if credentials is None:
        return None
    try:
        return get_current_auth(credentials=credentials, db=db)
    except AppError:
        return None


def require_platform_admin(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
) -> AuthenticatedContext:
    """Require an authenticated, active platform administrator (no unrestricted backdoor)."""
    if not auth.user.is_platform_admin:
        raise AppError(
            code="PLATFORM_ADMIN_REQUIRED",
            message="Platform administrator authorization is required.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return auth


def require_active_tenant_id(auth: AuthenticatedContext) -> uuid.UUID:
    """Resolve active workspace UUID strictly from the authenticated server-side session."""
    if auth.active_tenant_id is None:
        raise AppError(
            code="NO_ACTIVE_WORKSPACE",
            message="Select an active business workspace before accessing this resource.",
            status_code=status.HTTP_409_CONFLICT,
        )
    return auth.active_tenant_id
