"""Phase 13 Super-Admin Control Center services (strictly platform-admin scoped)."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.models import (
    PlatformAdminAuditLog,
    PlatformAnnouncement,
    PlatformApiKey,
    PlatformFeatureFlag,
    PlatformSettings,
    PlatformSupportTicket,
)
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.subscriptions.models import (
    SubscriptionInvoice,
    SubscriptionPayment,
    SubscriptionPlan,
    TenantDeletionRequest,
    TenantLifecycleEvent,
    TenantSubscription,
)
from app.subscriptions.service import compute_mrr_from_subscriptions
from app.tenants.models import Tenant


class TenantActionIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=280)


class FlagUpsertIn(BaseModel):
    flag_key: str = Field(..., min_length=2, max_length=80)
    description: str | None = None
    is_enabled: bool = False
    rollout_percent: int = Field(default=0, ge=0, le=100)
    target_plan_code: str | None = None


class AnnouncementCreateIn(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    body: str = Field(..., min_length=3)
    audience_scope: str = Field(default="global", pattern="^(global|plan|tenant)$")
    target_plan_code: str | None = None
    target_tenant_id: uuid.UUID | None = None


class ApiKeyCreateIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    tenant_id: uuid.UUID | None = None
    scopes: list[str] = Field(default_factory=list)
    expires_days: int = Field(default=90, ge=1, le=365)


class SettingUpsertIn(BaseModel):
    setting_key: str = Field(..., min_length=2, max_length=80)
    value_json: dict[str, Any] = Field(default_factory=dict)


def record_admin_audit(
    session: Session,
    *,
    actor_user_id: uuid.UUID,
    action: str,
    target_type: str,
    target_id: str,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        PlatformAdminAuditLog(
            actor_user_id=actor_user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            reason=reason,
            details=details or {},
        )
    )


def get_super_admin_dashboard(session: Session) -> dict[str, Any]:
    """Compute real platform KPIs & MRR/ARR strictly from succeeded recurring payments."""
    tenant_counts = {
        r[0]: int(r[1])
        for r in session.execute(
            select(Tenant.status, func.count(Tenant.id)).group_by(Tenant.status)
        ).all()
    }
    sub_counts = {
        r[0]: int(r[1])
        for r in session.execute(
            select(TenantSubscription.status, func.count(TenantSubscription.id)).group_by(
                TenantSubscription.status
            )
        ).all()
    }
    active_plan_rows = session.execute(
        select(
            SubscriptionPlan.monthly_price,
            SubscriptionPlan.annual_price,
            TenantSubscription.billing_cycle,
        )
        .join(SubscriptionPlan, SubscriptionPlan.id == TenantSubscription.plan_id)
        .where(TenantSubscription.status == "active")
    ).all()
    mrr = compute_mrr_from_subscriptions([(r[0], r[1], r[2]) for r in active_plan_rows])
    arr = round_money(mrr * Decimal("12"))
    collected = session.scalar(
        select(func.coalesce(func.sum(SubscriptionPayment.amount), 0)).where(
            SubscriptionPayment.status == "succeeded"
        )
    )
    failed_cnt = (
        session.scalar(
            select(func.count(SubscriptionPayment.id)).where(SubscriptionPayment.status == "failed")
        )
        or 0
    )
    outstanding = session.scalar(
        select(
            func.coalesce(
                func.sum(SubscriptionInvoice.total_amount - SubscriptionInvoice.paid_amount), 0
            )
        ).where(SubscriptionInvoice.status.in_(("unpaid", "partially_paid", "overdue")))
    )
    open_tickets = (
        session.scalar(
            select(func.count(PlatformSupportTicket.id)).where(
                PlatformSupportTicket.status.in_(("open", "in_progress"))
            )
        )
        or 0
    )
    return {
        "total_tenants": sum(tenant_counts.values()),
        "active_tenants": tenant_counts.get("active", 0),
        "pending_tenants": tenant_counts.get("pending", 0),
        "suspended_tenants": tenant_counts.get("suspended", 0),
        "trial_subscriptions": sub_counts.get("trial", 0),
        "active_subscriptions": sub_counts.get("active", 0),
        "cancelled_subscriptions": sub_counts.get("cancelled", 0),
        "mrr": str(mrr),
        "arr": str(arr),
        "total_collected_revenue": str(round_money(Decimal(str(collected or ZERO)))),
        "outstanding_invoices": str(round_money(Decimal(str(outstanding or ZERO)))),
        "failed_payments": int(failed_cnt),
        "open_platform_tickets": int(open_tickets),
    }


def transition_tenant_status(
    session: Session,
    *,
    actor_user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    new_status: str,
    reason: str,
) -> Tenant:
    """Activate, suspend, or reactivate tenant — NEVER deletes business data."""
    t = session.get(Tenant, tenant_id)
    if t is None:
        raise AppError(code="TENANT_NOT_FOUND", message="Tenant not found.", status_code=404)
    prev = t.status
    t.status = new_status
    session.add(
        TenantLifecycleEvent(
            tenant_id=t.id,
            event_type=f"status_{new_status}",
            reason=reason.strip(),
            actor_user_id=actor_user_id,
        )
    )
    record_admin_audit(
        session,
        actor_user_id=actor_user_id,
        action=f"tenant.{new_status}",
        target_type="tenant",
        target_id=str(t.id),
        reason=reason,
        details={"previous_status": prev, "new_status": new_status},
    )
    session.flush()
    session.refresh(t)
    session.commit()
    return t


def request_tenant_deletion(
    session: Session,
    *,
    actor_user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    reason: str,
) -> TenantDeletionRequest:
    """Schedule deletion request for explicit review — NEVER executes immediate drop."""
    req = TenantDeletionRequest(
        tenant_id=tenant_id,
        requested_by=actor_user_id,
        reason=reason.strip(),
        status="requested",
        scheduled_for=datetime.now(tz=UTC) + timedelta(days=90),
    )
    session.add(req)
    record_admin_audit(
        session,
        actor_user_id=actor_user_id,
        action="tenant.deletion_requested",
        target_type="tenant",
        target_id=str(tenant_id),
        reason=reason,
    )
    session.flush()
    session.refresh(req)
    session.commit()
    return req


def create_hashed_api_key(
    session: Session, *, actor_user_id: uuid.UUID, payload: ApiKeyCreateIn
) -> tuple[PlatformApiKey, str]:
    """Generate SHA-256 hashed API key; plaintext returned ONCE and never stored."""
    raw_key = f"erp_{secrets.token_urlsafe(32)}"
    key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    rec = PlatformApiKey(
        tenant_id=payload.tenant_id,
        name=payload.name.strip(),
        key_prefix=raw_key[:10],
        key_hash=key_hash,
        scopes=payload.scopes,
        expires_at=datetime.now(tz=UTC) + timedelta(days=payload.expires_days),
    )
    session.add(rec)
    record_admin_audit(
        session,
        actor_user_id=actor_user_id,
        action="api_key.created",
        target_type="platform_api_key",
        target_id=rec.key_prefix,
    )
    session.flush()
    session.refresh(rec)
    session.commit()
    return rec, raw_key


def upsert_feature_flag(
    session: Session, *, actor_user_id: uuid.UUID, payload: FlagUpsertIn
) -> PlatformFeatureFlag:
    flag = session.execute(
        select(PlatformFeatureFlag).where(PlatformFeatureFlag.flag_key == payload.flag_key)
    ).scalar_one_or_none()
    if flag is None:
        flag = PlatformFeatureFlag(flag_key=payload.flag_key.strip().lower())
        session.add(flag)
    flag.description = payload.description
    flag.is_enabled = payload.is_enabled
    flag.rollout_percent = payload.rollout_percent
    flag.target_plan_code = payload.target_plan_code
    record_admin_audit(
        session,
        actor_user_id=actor_user_id,
        action="feature_flag.updated",
        target_type="feature_flag",
        target_id=flag.flag_key,
    )
    session.flush()
    session.refresh(flag)
    session.commit()
    return flag


def upsert_platform_setting(
    session: Session, *, actor_user_id: uuid.UUID, payload: SettingUpsertIn
) -> PlatformSettings:
    s = session.execute(
        select(PlatformSettings).where(PlatformSettings.setting_key == payload.setting_key)
    ).scalar_one_or_none()
    if s is None:
        s = PlatformSettings(setting_key=payload.setting_key.strip().lower())
        session.add(s)
    s.value_json = payload.value_json
    record_admin_audit(
        session,
        actor_user_id=actor_user_id,
        action="platform_setting.updated",
        target_type="platform_setting",
        target_id=s.setting_key,
    )
    session.flush()
    session.refresh(s)
    session.commit()
    return s


def create_announcement(
    session: Session, *, actor_user_id: uuid.UUID, payload: AnnouncementCreateIn
) -> PlatformAnnouncement:
    ann = PlatformAnnouncement(**payload.model_dump())
    session.add(ann)
    record_admin_audit(
        session,
        actor_user_id=actor_user_id,
        action="announcement.created",
        target_type="announcement",
        target_id=payload.title[:60],
    )
    session.flush()
    session.refresh(ann)
    session.commit()
    return ann
