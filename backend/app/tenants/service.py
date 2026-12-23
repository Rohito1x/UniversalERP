"""Multi-tenant workspace resolution, switching, provisioning, and membership service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_tenant_event
from app.auth.models import User, UserSession
from app.auth.security import create_access_token, normalize_email
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.request_context import set_bound_tenant_id
from app.database.tenant_context import (
    clear_tenant_context,
    clear_user_context,
    set_tenant_context,
    set_user_context,
)
from app.tenants.models import Tenant, TenantUser
from app.tenants.schemas import (
    InviteMemberRequest,
    MemberResponse,
    SwitchTenantResponse,
    TenantWithMembershipResponse,
    UpdateMemberRequest,
)


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def provision_tenant(
    session: Session,
    *,
    tenant_name: str,
    tenant_slug: str,
    owner_user_id: uuid.UUID,
    tenant_status: str = "active",
) -> tuple[Tenant, TenantUser]:
    """Create a tenant, initial active owner membership, and audit event safely under RLS.

    Intended for Phase 2 integration/admin provisioning and Phase 3 onboarding activation.
    """
    tenant_id = uuid.uuid4()
    set_tenant_context(session, tenant_id)
    tenant = Tenant(
        id=tenant_id,
        tenant_name=tenant_name.strip(),
        tenant_slug=tenant_slug.strip().lower(),
        status=tenant_status,
    )
    session.add(tenant)
    session.flush()

    membership = TenantUser(
        tenant_id=tenant.id,
        user_id=owner_user_id,
        membership_role="owner",
        membership_status="active",
        joined_at=_utc_now(),
    )
    session.add(membership)
    session.flush()

    record_tenant_event(
        session,
        tenant_id=tenant.id,
        actor_user_id=owner_user_id,
        action="tenant.provisioned",
        resource_type="tenant",
        resource_id=str(tenant.id),
        metadata={"tenant_slug": tenant.tenant_slug},
    )
    # Refresh BEFORE commit: transaction-local RLS GUC resets automatically on commit.
    session.refresh(tenant)
    session.refresh(membership)
    session.commit()
    return tenant, membership


def list_user_tenants(session: Session, user_id: uuid.UUID) -> list[TenantWithMembershipResponse]:
    """Return workspaces where the authenticated user holds an active membership."""
    set_user_context(session, user_id)
    try:
        rows = session.execute(
            select(Tenant, TenantUser)
            .join(TenantUser, TenantUser.tenant_id == Tenant.id)
            .where(
                TenantUser.user_id == user_id,
                TenantUser.membership_status == "active",
            )
            .order_by(Tenant.tenant_name.asc())
        ).all()
    finally:
        clear_user_context(session)

    return [
        TenantWithMembershipResponse(
            id=tenant.id,
            tenant_name=tenant.tenant_name,
            tenant_slug=tenant.tenant_slug,
            status=tenant.status,
            membership_role=membership.membership_role,
            membership_status=membership.membership_status,
            joined_at=membership.joined_at,
        )
        for tenant, membership in rows
    ]


def resolve_authorized_tenant(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    bind_tenant_context: bool = True,
) -> tuple[Tenant, TenantUser]:
    """Verify active membership AND active tenant, then bind transaction-local tenant context."""
    set_user_context(session, user_id)
    try:
        row = session.execute(
            select(Tenant, TenantUser)
            .join(TenantUser, TenantUser.tenant_id == Tenant.id)
            .where(
                Tenant.id == tenant_id,
                TenantUser.user_id == user_id,
            )
        ).first()
    finally:
        clear_user_context(session)

    if row is None:
        # Uniform 404 avoids confirming existence of unauthorized tenant UUIDs.
        raise AppError(
            code="TENANT_NOT_FOUND",
            message="Workspace was not found or access is denied.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    tenant, membership = row
    if membership.membership_status == "removed":
        raise AppError(
            code="TENANT_NOT_FOUND",
            message="Workspace was not found or access is denied.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if membership.membership_status != "active":
        raise AppError(
            code="MEMBERSHIP_NOT_ACTIVE",
            message="Your membership in this workspace is not active.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if tenant.status != "active":
        raise AppError(
            code="TENANT_NOT_ACTIVE",
            message="This workspace is currently suspended or inactive.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if bind_tenant_context:
        set_tenant_context(session, tenant.id)
        set_bound_tenant_id(str(tenant.id))

    return tenant, membership


def switch_workspace(
    session: Session,
    *,
    user_id: uuid.UUID,
    user_session: UserSession,
    target_tenant_id: uuid.UUID,
    mfa_verified: bool,
) -> SwitchTenantResponse:
    tenant, membership = resolve_authorized_tenant(
        session,
        user_id=user_id,
        tenant_id=target_tenant_id,
        bind_tenant_context=True,
    )
    user_session.active_tenant_id = tenant.id
    user_session.last_activity_at = _utc_now()

    record_tenant_event(
        session,
        tenant_id=tenant.id,
        actor_user_id=user_id,
        action="workspace.switched",
        resource_type="session",
        resource_id=str(user_session.id),
    )
    session.commit()

    settings = get_settings()
    access_token, expires_in = create_access_token(
        user_id=user_id,
        session_identifier=user_session.session_identifier,
        active_tenant_id=tenant.id,
        mfa_verified=mfa_verified,
        settings=settings,
    )
    return SwitchTenantResponse(
        access_token=access_token,
        expires_in=expires_in,
        active_tenant=TenantWithMembershipResponse(
            id=tenant.id,
            tenant_name=tenant.tenant_name,
            tenant_slug=tenant.tenant_slug,
            status=tenant.status,
            membership_role=membership.membership_role,
            membership_status=membership.membership_status,
            joined_at=membership.joined_at,
        ),
    )


def _require_member_admin(actor_membership: TenantUser) -> None:
    if actor_membership.membership_role not in ("owner", "admin"):
        raise AppError(
            code="FORBIDDEN",
            message="Only workspace owners or admins can manage memberships.",
            status_code=status.HTTP_403_FORBIDDEN,
        )


def _count_active_owners(session: Session, tenant_id: uuid.UUID) -> int:
    count = session.execute(
        select(func.count(TenantUser.id)).where(
            TenantUser.tenant_id == tenant_id,
            TenantUser.membership_role == "owner",
            TenantUser.membership_status == "active",
        )
    ).scalar_one()
    return int(count)


def list_tenant_members(
    session: Session, *, actor_user_id: uuid.UUID, tenant_id: uuid.UUID
) -> list[MemberResponse]:
    resolve_authorized_tenant(session, user_id=actor_user_id, tenant_id=tenant_id)
    rows = session.execute(
        select(TenantUser, User)
        .join(User, User.id == TenantUser.user_id)
        .where(
            TenantUser.tenant_id == tenant_id,
            TenantUser.membership_status != "removed",
        )
        .order_by(TenantUser.created_at.asc())
    ).all()
    return [
        MemberResponse(
            id=membership.id,
            tenant_id=membership.tenant_id,
            user_id=membership.user_id,
            full_name=user.full_name,
            email=user.email,
            membership_role=membership.membership_role,
            membership_status=membership.membership_status,
            joined_at=membership.joined_at,
            created_at=membership.created_at,
        )
        for membership, user in rows
    ]


def invite_tenant_member(
    session: Session,
    *,
    actor_user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    payload: InviteMemberRequest,
) -> MemberResponse:
    _, actor_membership = resolve_authorized_tenant(
        session, user_id=actor_user_id, tenant_id=tenant_id
    )
    _require_member_admin(actor_membership)

    if payload.membership_role == "owner" and actor_membership.membership_role != "owner":
        raise AppError(
            code="FORBIDDEN",
            message="Only an existing owner can invite another owner.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    target_user = session.execute(
        select(User).where(User.normalized_email == normalize_email(str(payload.email)))
    ).scalar_one_or_none()
    if target_user is None:
        raise AppError(
            code="USER_NOT_FOUND",
            message="No registered user was found for that email address.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    existing = session.execute(
        select(TenantUser).where(
            TenantUser.tenant_id == tenant_id,
            TenantUser.user_id == target_user.id,
        )
    ).scalar_one_or_none()

    if existing is not None:
        if existing.membership_status != "removed":
            raise AppError(
                code="MEMBER_ALREADY_EXISTS",
                message="This user already has a membership record in this workspace.",
                status_code=status.HTTP_409_CONFLICT,
            )
        existing.membership_role = payload.membership_role
        existing.membership_status = "invited"
        existing.joined_at = None
        membership = existing
    else:
        membership = TenantUser(
            tenant_id=tenant_id,
            user_id=target_user.id,
            membership_role=payload.membership_role,
            membership_status="invited",
            joined_at=None,
        )
        session.add(membership)
        session.flush()

    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="member.invited",
        resource_type="tenant_user",
        resource_id=str(membership.id),
        metadata={"target_user_id": str(target_user.id), "role": payload.membership_role},
    )
    session.refresh(membership)
    session.commit()

    return MemberResponse(
        id=membership.id,
        tenant_id=membership.tenant_id,
        user_id=target_user.id,
        full_name=target_user.full_name,
        email=target_user.email,
        membership_role=membership.membership_role,
        membership_status=membership.membership_status,
        joined_at=membership.joined_at,
        created_at=membership.created_at,
    )


def update_tenant_member(
    session: Session,
    *,
    actor_user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    target_user_id: uuid.UUID,
    payload: UpdateMemberRequest,
) -> MemberResponse:
    _, actor_membership = resolve_authorized_tenant(
        session, user_id=actor_user_id, tenant_id=tenant_id
    )
    _require_member_admin(actor_membership)

    if target_user_id == actor_user_id:
        raise AppError(
            code="SELF_MODIFICATION_FORBIDDEN",
            message="Users cannot modify their own workspace role or membership status.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    row = session.execute(
        select(TenantUser, User)
        .join(User, User.id == TenantUser.user_id)
        .where(
            TenantUser.tenant_id == tenant_id,
            TenantUser.user_id == target_user_id,
            TenantUser.membership_status != "removed",
        )
        .with_for_update(of=TenantUser)
    ).first()
    if row is None:
        raise AppError(
            code="MEMBER_NOT_FOUND",
            message="Member was not found in this workspace.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    membership, target_user = row

    if (
        membership.membership_role == "owner" or payload.membership_role == "owner"
    ) and actor_membership.membership_role != "owner":
        raise AppError(
            code="FORBIDDEN",
            message="Only an owner can grant or alter owner privileges.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    next_role = payload.membership_role or membership.membership_role
    next_status = payload.membership_status or membership.membership_status

    # Protect against leaving the workspace with zero active owners.
    is_losing_active_owner = (
        membership.membership_role == "owner"
        and membership.membership_status == "active"
        and (next_role != "owner" or next_status != "active")
    )
    if is_losing_active_owner and _count_active_owners(session, tenant_id) <= 1:
        raise AppError(
            code="LAST_OWNER_PROTECTED",
            message="Cannot demote or suspend the last active owner of the workspace.",
            status_code=status.HTTP_409_CONFLICT,
        )

    membership.membership_role = next_role
    membership.membership_status = next_status
    if next_status == "active" and membership.joined_at is None:
        membership.joined_at = _utc_now()

    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="member.updated",
        resource_type="tenant_user",
        resource_id=str(membership.id),
        metadata={
            "target_user_id": str(target_user_id),
            "role": next_role,
            "status": next_status,
        },
    )
    session.refresh(membership)
    session.commit()

    return MemberResponse(
        id=membership.id,
        tenant_id=membership.tenant_id,
        user_id=target_user.id,
        full_name=target_user.full_name,
        email=target_user.email,
        membership_role=membership.membership_role,
        membership_status=membership.membership_status,
        joined_at=membership.joined_at,
        created_at=membership.created_at,
    )


def remove_tenant_member(
    session: Session,
    *,
    actor_user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    target_user_id: uuid.UUID,
) -> None:
    _, actor_membership = resolve_authorized_tenant(
        session, user_id=actor_user_id, tenant_id=tenant_id
    )
    _require_member_admin(actor_membership)

    membership = session.execute(
        select(TenantUser)
        .where(
            TenantUser.tenant_id == tenant_id,
            TenantUser.user_id == target_user_id,
            TenantUser.membership_status != "removed",
        )
        .with_for_update()
    ).scalar_one_or_none()
    if membership is None:
        raise AppError(
            code="MEMBER_NOT_FOUND",
            message="Member was not found in this workspace.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    if membership.membership_role == "owner":
        if actor_membership.membership_role != "owner":
            raise AppError(
                code="FORBIDDEN",
                message="Only an owner can remove another owner.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if (
            membership.membership_status == "active"
            and _count_active_owners(session, tenant_id) <= 1
        ):
            raise AppError(
                code="LAST_OWNER_PROTECTED",
                message="Cannot remove the last active owner of the workspace.",
                status_code=status.HTTP_409_CONFLICT,
            )

    membership.membership_status = "removed"
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="member.removed",
        resource_type="tenant_user",
        resource_id=str(membership.id),
        metadata={"target_user_id": str(target_user_id)},
    )
    session.commit()
    clear_tenant_context(session)
