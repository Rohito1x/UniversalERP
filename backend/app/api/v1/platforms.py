"""FastAPI endpoints for Industry Platform Selection, Access Control & Super Admin Registry."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    AuthenticatedContext,
    get_client_ip,
    get_current_auth,
    require_active_tenant_id,
    require_platform_admin,
)
from app.database.session import get_db
from app.platforms.models import IndustryPlatform, PlatformChangeRequest
from app.platforms.schemas import (
    PlatformAuditLogOut,
    PlatformChangeImpactOut,
    PlatformChangeRequestCreate,
    PlatformChangeRequestOut,
    PlatformChangeRequestReview,
    PlatformContextOut,
    PlatformCreateRequest,
    PlatformModuleMappingOut,
    PlatformModulesBulkUpdateRequest,
    PlatformSummaryOut,
    PlatformUpdateRequest,
    SelectPlatformRequest,
    SelectPlatformResponse,
    UserPlatformMembershipOut,
)
from app.platforms.service import (
    _to_change_request_out,
    assess_platform_change_impact,
    build_platform_context,
    create_platform_admin,
    create_platform_change_request,
    get_platform_modules_admin,
    get_tenant_available_modules,
    list_all_platforms_admin,
    list_change_requests_admin,
    list_platform_audit_logs_admin,
    list_public_platforms,
    list_user_platforms,
    review_platform_change_request,
    select_or_switch_platform,
    update_platform_admin,
    update_platform_modules_admin,
)
from app.tenants.service import resolve_authorized_tenant

router = APIRouter(tags=["Industry Platforms"])


# --- Public platform discovery (onboarding / registration) ---
@router.get(
    "/platforms",
    response_model=list[PlatformSummaryOut],
    summary="List active industry platforms available for business onboarding",
)
def get_platforms(
    db: Annotated[Session, Depends(get_db)],
) -> list[PlatformSummaryOut]:
    return list_public_platforms(db)


# --- Authenticated login routing & platform session context ---
@router.get(
    "/auth/my-platforms",
    response_model=list[UserPlatformMembershipOut],
    summary="List ONLY the authenticated user's authorized active business platforms",
)
def get_my_platforms(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[UserPlatformMembershipOut]:
    return list_user_platforms(db, auth.user.id)


@router.get(
    "/auth/platform-context",
    response_model=PlatformContextOut,
    summary="Fetch authoritative active platform context, allowed modules, and routes",
)
def get_platform_context(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> PlatformContextOut:
    tenant_id = require_active_tenant_id(auth)
    return build_platform_context(db, user_id=auth.user.id, tenant_id=tenant_id)


@router.post(
    "/auth/select-platform",
    response_model=SelectPlatformResponse,
    summary="Validate and bind authorized platform context to the current session",
)
def select_platform(
    payload: SelectPlatformRequest,
    request: Request,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SelectPlatformResponse:
    return select_or_switch_platform(
        db,
        user=auth.user,
        user_session=auth.session,
        mfa_verified=auth.mfa_verified,
        tenant_id=payload.tenant_id,
        platform_id=payload.platform_id,
        platform_code=payload.platform_code,
        action="platform_selected",
        ip_address=get_client_ip(request),
        device_info=request.headers.get("User-Agent"),
    )


@router.post(
    "/auth/switch-platform",
    response_model=SelectPlatformResponse,
    summary="Switch active workspace/platform after full backend revalidation",
)
def switch_platform(
    payload: SelectPlatformRequest,
    request: Request,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SelectPlatformResponse:
    return select_or_switch_platform(
        db,
        user=auth.user,
        user_session=auth.session,
        mfa_verified=auth.mfa_verified,
        tenant_id=payload.tenant_id,
        platform_id=payload.platform_id,
        platform_code=payload.platform_code,
        action="platform_switched",
        ip_address=get_client_ip(request),
        device_info=request.headers.get("User-Agent"),
    )


# --- Tenant platform management ---
@router.get(
    "/tenant/platform",
    response_model=PlatformContextOut,
    summary="Return the active workspace's primary industry platform configuration",
)
def get_tenant_platform(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> PlatformContextOut:
    tenant_id = require_active_tenant_id(auth)
    return build_platform_context(db, user_id=auth.user.id, tenant_id=tenant_id)


@router.get(
    "/tenant/available-modules",
    response_model=list[PlatformModuleMappingOut],
    summary="List ONLY modules permitted for the workspace's active primary platform",
)
def get_available_modules_for_tenant(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[PlatformModuleMappingOut]:
    tenant_id = require_active_tenant_id(auth)
    return get_tenant_available_modules(db, user_id=auth.user.id, tenant_id=tenant_id)


@router.get(
    "/tenant/platform-change-impact/{target_platform_id}",
    response_model=PlatformChangeImpactOut,
    summary="Preview data/module impact before submitting a platform migration request",
)
def preview_platform_change(
    target_platform_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> PlatformChangeImpactOut:
    tenant_id = require_active_tenant_id(auth)
    resolve_authorized_tenant(db, user_id=auth.user.id, tenant_id=tenant_id)
    return assess_platform_change_impact(
        db, tenant_id=tenant_id, target_platform_id=target_platform_id
    )


@router.post(
    "/tenant/platform-change-request",
    response_model=PlatformChangeRequestOut,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a controlled platform change request (owner/admin only)",
)
def submit_platform_change_request(
    payload: PlatformChangeRequestCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> PlatformChangeRequestOut:
    tenant_id = require_active_tenant_id(auth)
    return create_platform_change_request(
        db,
        user_id=auth.user.id,
        tenant_id=tenant_id,
        target_platform_id=payload.target_platform_id,
        reason=payload.reason,
        owner_confirmed=payload.owner_confirmed,
    )


@router.get(
    "/tenant/platform-change-requests",
    response_model=list[PlatformChangeRequestOut],
    summary="List platform migration requests for the active workspace",
)
def list_tenant_change_requests(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[PlatformChangeRequestOut]:
    tenant_id = require_active_tenant_id(auth)
    resolve_authorized_tenant(db, user_id=auth.user.id, tenant_id=tenant_id)
    platforms = {p.id: p.platform_code for p in db.scalars(select(IndustryPlatform)).all()}
    rows = db.scalars(
        select(PlatformChangeRequest)
        .where(PlatformChangeRequest.tenant_id == tenant_id)
        .order_by(desc(PlatformChangeRequest.created_at))
    ).all()
    return [
        _to_change_request_out(
            r,
            platforms.get(r.current_platform_id),
            platforms.get(r.target_platform_id),
        )
        for r in rows
    ]


# --- Super Admin Platform Registry management ---
@router.get(
    "/admin/platforms",
    response_model=list[PlatformSummaryOut],
    summary="List all platforms including inactive (super admin only)",
)
def admin_list_platforms(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[PlatformSummaryOut]:
    return list_all_platforms_admin(db, auth.user.id)


@router.post(
    "/admin/platforms",
    response_model=PlatformSummaryOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new industry platform (super admin only)",
)
def admin_create_platform(
    payload: PlatformCreateRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> PlatformSummaryOut:
    return create_platform_admin(db, admin_user_id=auth.user.id, payload=payload)


@router.put(
    "/admin/platforms/{platform_id}",
    response_model=PlatformSummaryOut,
    summary="Update platform metadata, status, or dashboard config (super admin only)",
)
def admin_update_platform(
    platform_id: uuid.UUID,
    payload: PlatformUpdateRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> PlatformSummaryOut:
    return update_platform_admin(
        db, admin_user_id=auth.user.id, platform_id=platform_id, payload=payload
    )


@router.get(
    "/admin/platforms/{platform_id}/modules",
    response_model=list[PlatformModuleMappingOut],
    summary="Inspect module mappings for a platform (super admin only)",
)
def admin_get_platform_modules(
    platform_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[PlatformModuleMappingOut]:
    return get_platform_modules_admin(db, admin_user_id=auth.user.id, platform_id=platform_id)


@router.put(
    "/admin/platforms/{platform_id}/modules",
    response_model=list[PlatformModuleMappingOut],
    summary="Update module mappings for a platform (super admin only)",
)
def admin_update_platform_modules(
    platform_id: uuid.UUID,
    payload: PlatformModulesBulkUpdateRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[PlatformModuleMappingOut]:
    return update_platform_modules_admin(
        db, admin_user_id=auth.user.id, platform_id=platform_id, payload=payload
    )


@router.get(
    "/admin/platform-change-requests",
    response_model=list[PlatformChangeRequestOut],
    summary="List all tenant platform migration requests (super admin only)",
)
def admin_list_change_requests(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[PlatformChangeRequestOut]:
    return list_change_requests_admin(db, admin_user_id=auth.user.id)


@router.post(
    "/admin/platform-change-requests/{request_id}/review",
    response_model=PlatformChangeRequestOut,
    summary="Approve or reject a platform migration request (super admin only)",
)
def admin_review_change_request(
    request_id: uuid.UUID,
    payload: PlatformChangeRequestReview,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> PlatformChangeRequestOut:
    return review_platform_change_request(
        db,
        admin_user_id=auth.user.id,
        request_id=request_id,
        decision=payload.decision,
        review_notes=payload.review_notes,
    )


@router.get(
    "/admin/platform-audit-logs",
    response_model=list[PlatformAuditLogOut],
    summary="Inspect append-only platform access & routing audit logs (super admin only)",
)
def admin_list_audit_logs(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = 100,
) -> list[PlatformAuditLogOut]:
    return list_platform_audit_logs_admin(db, admin_user_id=auth.user.id, limit=limit)
