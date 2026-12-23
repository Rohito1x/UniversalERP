"""Tenant workspace and membership management routes under /api/v1/tenants."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth
from app.auth.schemas import MessageResponse
from app.database.session import get_db
from app.tenants.schemas import (
    InviteMemberRequest,
    MemberResponse,
    SwitchTenantRequest,
    SwitchTenantResponse,
    TenantWithMembershipResponse,
    UpdateMemberRequest,
)
from app.tenants.service import (
    invite_tenant_member,
    list_tenant_members,
    list_user_tenants,
    remove_tenant_member,
    resolve_authorized_tenant,
    switch_workspace,
    update_tenant_member,
)

router = APIRouter(prefix="/tenants", tags=["Tenants"])


@router.get(
    "",
    response_model=list[TenantWithMembershipResponse],
    summary="List workspaces where the authenticated user has active membership",
)
def get_tenants(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TenantWithMembershipResponse]:
    return list_user_tenants(db, auth.user.id)


@router.post(
    "/switch",
    response_model=SwitchTenantResponse,
    summary="Switch active workspace context after verifying membership and tenant status",
)
def switch_tenant(
    payload: SwitchTenantRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SwitchTenantResponse:
    return switch_workspace(
        db,
        user_id=auth.user.id,
        user_session=auth.session,
        target_tenant_id=payload.tenant_id,
        mfa_verified=auth.mfa_verified,
    )


@router.get(
    "/{tenant_id}",
    response_model=TenantWithMembershipResponse,
    summary="Get an authorized workspace detail under RLS tenant context",
)
def get_tenant(
    tenant_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> TenantWithMembershipResponse:
    tenant, membership = resolve_authorized_tenant(
        db,
        user_id=auth.user.id,
        tenant_id=tenant_id,
        bind_tenant_context=True,
    )
    return TenantWithMembershipResponse(
        id=tenant.id,
        tenant_name=tenant.tenant_name,
        tenant_slug=tenant.tenant_slug,
        status=tenant.status,
        membership_role=membership.membership_role,
        membership_status=membership.membership_status,
        joined_at=membership.joined_at,
    )


@router.get(
    "/{tenant_id}/members",
    response_model=list[MemberResponse],
    summary="List members of an authorized workspace",
)
def get_members(
    tenant_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[MemberResponse]:
    return list_tenant_members(db, actor_user_id=auth.user.id, tenant_id=tenant_id)


@router.post(
    "/{tenant_id}/members/invite",
    response_model=MemberResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Invite an existing user into the workspace (owner/admin only)",
)
def invite_member(
    tenant_id: uuid.UUID,
    payload: InviteMemberRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> MemberResponse:
    return invite_tenant_member(
        db,
        actor_user_id=auth.user.id,
        tenant_id=tenant_id,
        payload=payload,
    )


@router.put(
    "/{tenant_id}/members/{user_id}",
    response_model=MemberResponse,
    summary="Update a workspace member's role or status (owner/admin only, no self-escalation)",
)
def update_member(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: UpdateMemberRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> MemberResponse:
    return update_tenant_member(
        db,
        actor_user_id=auth.user.id,
        tenant_id=tenant_id,
        target_user_id=user_id,
        payload=payload,
    )


@router.delete(
    "/{tenant_id}/members/{user_id}",
    response_model=MessageResponse,
    summary="Remove a member from the workspace (owner/admin only, protects last owner)",
)
def delete_member(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    remove_tenant_member(
        db,
        actor_user_id=auth.user.id,
        tenant_id=tenant_id,
        target_user_id=user_id,
    )
    return MessageResponse(message="Member removed from workspace.")
