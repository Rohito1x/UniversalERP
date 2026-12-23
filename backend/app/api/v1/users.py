"""Authenticated user profile, session, device, and login-history routes."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth
from app.auth.schemas import (
    DeviceResponse,
    LoginHistoryItemResponse,
    MessageResponse,
    SessionResponse,
    UpdateUserRequest,
    UserResponse,
)
from app.auth.service import (
    list_login_history,
    list_user_devices,
    list_user_sessions,
    revoke_user_session,
    update_user_profile,
)
from app.database.session import get_db

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserResponse, summary="Get authenticated user profile")
def get_me(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
) -> UserResponse:
    return UserResponse.model_validate(auth.user)


@router.put("/me", response_model=UserResponse, summary="Update authenticated user profile")
def put_me(
    payload: UpdateUserRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    updated = update_user_profile(db, auth.user, payload)
    return UserResponse.model_validate(updated)


@router.get(
    "/me/sessions",
    response_model=list[SessionResponse],
    summary="List authenticated user's sessions",
)
def get_my_sessions(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[SessionResponse]:
    return list_user_sessions(db, auth.user.id, current_session_id=auth.session.id)


@router.delete(
    "/me/sessions/{session_id}",
    response_model=MessageResponse,
    summary="Revoke a specific session belonging to the authenticated user",
)
def delete_my_session(
    session_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    revoke_user_session(db, user_id=auth.user.id, target_session_id=session_id)
    return MessageResponse(message="Session revoked successfully.")


@router.get(
    "/me/login-history",
    response_model=list[LoginHistoryItemResponse],
    summary="List authenticated user's recent login history",
)
def get_my_login_history(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[LoginHistoryItemResponse]:
    rows = list_login_history(db, auth.user.id, limit=limit, offset=offset)
    return [
        LoginHistoryItemResponse(
            id=row.id,
            ip_address=str(row.ip_address) if row.ip_address else None,
            user_agent=row.user_agent,
            status=row.status,
            attempted_at=row.attempted_at,
        )
        for row in rows
    ]


@router.get(
    "/me/devices",
    response_model=list[DeviceResponse],
    summary="List authenticated user's known devices",
)
def get_my_devices(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[DeviceResponse]:
    rows = list_user_devices(db, auth.user.id)
    return [DeviceResponse.model_validate(row) for row in rows]
