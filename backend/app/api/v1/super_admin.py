"""Phase 13 Super-Admin Control Center APIs (/api/v1/super-admin/*)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin import service as adm_svc
from app.admin.models import (
    PlatformAdminAuditLog,
    PlatformAnnouncement,
    PlatformApiKey,
    PlatformFeatureFlag,
    PlatformSupportTicket,
)
from app.auth.dependencies import AuthenticatedContext, require_platform_admin
from app.database.session import get_db
from app.database.tenant_context import set_platform_admin_context
from app.subscriptions import service as sub_svc
from app.subscriptions.models import SubscriptionPlan
from app.tenants.models import Tenant

router = APIRouter(prefix="/super-admin", tags=["Super Admin Control Center"])


def _bind_admin(db: Session, auth: AuthenticatedContext) -> uuid.UUID:
    # Bind verified platform-admin user context AND admin mode GUC.
    # PostgreSQL RLS verifies users.is_platform_admin = true inside app_is_platform_admin().
    set_platform_admin_context(db, auth.user.id)
    return auth.user.id


@router.get("/dashboard")
def admin_dashboard(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    _bind_admin(db, auth)
    return adm_svc.get_super_admin_dashboard(db)


@router.get("/tenants")
def admin_list_tenants(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    _bind_admin(db, auth)
    rows = db.execute(select(Tenant).order_by(Tenant.created_at.desc())).scalars().all()
    return [
        {
            "id": str(t.id),
            "tenant_name": t.tenant_name,
            "tenant_slug": t.tenant_slug,
            "status": t.status,
            "plan_tier": t.plan_tier,
            "created_at": t.created_at.isoformat(),
        }
        for t in rows
    ]


@router.post("/tenants/{tenant_id}/suspend")
def admin_suspend_tenant(
    tenant_id: uuid.UUID,
    payload: adm_svc.TenantActionIn,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    uid = _bind_admin(db, auth)
    t = adm_svc.transition_tenant_status(
        db, actor_user_id=uid, tenant_id=tenant_id, new_status="suspended", reason=payload.reason
    )
    return {"id": str(t.id), "status": t.status}


@router.post("/tenants/{tenant_id}/activate")
def admin_activate_tenant(
    tenant_id: uuid.UUID,
    payload: adm_svc.TenantActionIn,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    uid = _bind_admin(db, auth)
    t = adm_svc.transition_tenant_status(
        db, actor_user_id=uid, tenant_id=tenant_id, new_status="active", reason=payload.reason
    )
    return {"id": str(t.id), "status": t.status}


@router.post("/tenants/{tenant_id}/deletion-request", status_code=status.HTTP_201_CREATED)
def admin_request_deletion(
    tenant_id: uuid.UUID,
    payload: adm_svc.TenantActionIn,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    uid = _bind_admin(db, auth)
    req = adm_svc.request_tenant_deletion(
        db, actor_user_id=uid, tenant_id=tenant_id, reason=payload.reason
    )
    return {
        "id": str(req.id),
        "status": req.status,
        "scheduled_for": req.scheduled_for.isoformat() if req.scheduled_for else None,
    }


@router.get("/plans")
def admin_list_plans(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    _bind_admin(db, auth)
    rows = db.execute(select(SubscriptionPlan)).scalars().all()
    return [
        {
            "id": str(p.id),
            "code": p.code,
            "name": p.name,
            "monthly_price": str(p.monthly_price),
            "annual_price": str(p.annual_price),
            "currency": p.currency,
            "trial_days": p.trial_days,
        }
        for p in rows
    ]


@router.post("/plans", status_code=status.HTTP_201_CREATED)
def admin_create_plan(
    payload: sub_svc.PlanCreate,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    uid = _bind_admin(db, auth)
    plan = sub_svc.create_plan(db, payload)
    set_platform_admin_context(db, uid)
    adm_svc.record_admin_audit(
        db, actor_user_id=uid, action="plan.created", target_type="plan", target_id=str(plan.id)
    )
    db.commit()
    return {"id": str(plan.id), "code": plan.code, "name": plan.name}


@router.get("/feature-flags")
def admin_list_flags(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    _bind_admin(db, auth)
    rows = db.execute(select(PlatformFeatureFlag)).scalars().all()
    return [
        {"flag_key": f.flag_key, "is_enabled": f.is_enabled, "rollout_percent": f.rollout_percent}
        for f in rows
    ]


@router.put("/feature-flags")
def admin_upsert_flag(
    payload: adm_svc.FlagUpsertIn,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    uid = _bind_admin(db, auth)
    f = adm_svc.upsert_feature_flag(db, actor_user_id=uid, payload=payload)
    return {"flag_key": f.flag_key, "is_enabled": f.is_enabled}


@router.put("/settings")
def admin_upsert_setting(
    payload: adm_svc.SettingUpsertIn,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    uid = _bind_admin(db, auth)
    s = adm_svc.upsert_platform_setting(db, actor_user_id=uid, payload=payload)
    return {"setting_key": s.setting_key}


@router.post("/announcements", status_code=status.HTTP_201_CREATED)
def admin_create_announcement(
    payload: adm_svc.AnnouncementCreateIn,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    uid = _bind_admin(db, auth)
    a = adm_svc.create_announcement(db, actor_user_id=uid, payload=payload)
    return {"id": str(a.id), "title": a.title}


@router.get("/announcements")
def admin_list_announcements(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    _bind_admin(db, auth)
    rows = (
        db.execute(select(PlatformAnnouncement).order_by(PlatformAnnouncement.published_at.desc()))
        .scalars()
        .all()
    )
    return [{"id": str(a.id), "title": a.title, "audience_scope": a.audience_scope} for a in rows]


@router.get("/api-keys")
def admin_list_api_keys(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    _bind_admin(db, auth)
    rows = db.execute(select(PlatformApiKey)).scalars().all()
    return [
        {"id": str(k.id), "name": k.name, "key_prefix": k.key_prefix, "is_revoked": k.is_revoked}
        for k in rows
    ]


@router.post("/api-keys", status_code=status.HTTP_201_CREATED)
def admin_create_api_key(
    payload: adm_svc.ApiKeyCreateIn,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    uid = _bind_admin(db, auth)
    rec, plaintext_once = adm_svc.create_hashed_api_key(db, actor_user_id=uid, payload=payload)
    return {"id": str(rec.id), "key_prefix": rec.key_prefix, "api_key_shown_once": plaintext_once}


@router.get("/support-tickets")
def admin_list_tickets(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    _bind_admin(db, auth)
    rows = (
        db.execute(select(PlatformSupportTicket).order_by(PlatformSupportTicket.created_at.desc()))
        .scalars()
        .all()
    )
    return [
        {"id": str(t.id), "tenant_id": str(t.tenant_id), "subject": t.subject, "status": t.status}
        for t in rows
    ]


@router.get("/audit-logs")
def admin_list_audit_logs(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    _bind_admin(db, auth)
    rows = (
        db.execute(
            select(PlatformAdminAuditLog)
            .order_by(PlatformAdminAuditLog.created_at.desc())
            .limit(100)
        )
        .scalars()
        .all()
    )
    return [
        {
            "action": a.action,
            "target_type": a.target_type,
            "target_id": a.target_id,
            "reason": a.reason,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]
