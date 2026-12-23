"""Tenant-facing Subscription Billing, Usage, White-Label Domains & Payment Webhooks."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.database.session import get_db
from app.subscriptions import service as sub_svc
from app.subscriptions.models import (
    SubscriptionEntitlement,
    SubscriptionInvoice,
    SubscriptionPlan,
    TenantCustomDomain,
    TenantSubscription,
    TenantUsageAggregate,
)
from app.tenants.service import resolve_authorized_tenant

router = APIRouter(prefix="/subscriptions", tags=["Tenant Subscriptions & Billing"])
webhook_router = APIRouter(prefix="/payment-webhooks", tags=["Payment Webhooks"])


@router.get("/plans")
def list_public_plans(
    _auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    rows = (
        db.execute(
            select(SubscriptionPlan).where(
                SubscriptionPlan.is_active.is_(True), SubscriptionPlan.is_public.is_(True)
            )
        )
        .scalars()
        .all()
    )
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


@router.get("/current")
def get_current_subscription(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tenant, _ = resolve_authorized_tenant(
        db, user_id=auth.user.id, tenant_id=require_active_tenant_id(auth)
    )
    sub = db.execute(
        select(TenantSubscription)
        .where(TenantSubscription.tenant_id == tenant.id)
        .order_by(TenantSubscription.started_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    ents = (
        db.execute(
            select(SubscriptionEntitlement).where(SubscriptionEntitlement.tenant_id == tenant.id)
        )
        .scalars()
        .all()
    )
    return {
        "subscription": (
            {
                "id": str(sub.id),
                "plan_id": str(sub.plan_id),
                "billing_cycle": sub.billing_cycle,
                "status": sub.status,
                "current_period_end": sub.current_period_end.isoformat(),
            }
            if sub
            else None
        ),
        "entitlements": [
            {"feature_key": e.feature_key, "limit_value": e.limit_value, "is_enabled": e.is_enabled}
            for e in ents
        ],
    }


@router.post("/subscribe", status_code=status.HTTP_201_CREATED)
def post_subscribe(
    payload: sub_svc.SubscribeIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tenant, _ = resolve_authorized_tenant(
        db, user_id=auth.user.id, tenant_id=require_active_tenant_id(auth)
    )
    sub, inv = sub_svc.activate_or_change_subscription(
        db, tenant_id=tenant.id, actor_user_id=auth.user.id, payload=payload
    )
    return {
        "subscription_id": str(sub.id),
        "status": sub.status,
        "invoice_number": inv.invoice_number if inv else None,
    }


@router.post("/cancel")
def post_cancel(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    tenant, _ = resolve_authorized_tenant(
        db, user_id=auth.user.id, tenant_id=require_active_tenant_id(auth)
    )
    sub = sub_svc.cancel_subscription(
        db, tenant_id=tenant.id, actor_user_id=auth.user.id, reason="Tenant requested cancellation"
    )
    return {"status": sub.status}


@router.get("/invoices")
def list_sub_invoices(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tenant, _ = resolve_authorized_tenant(
        db, user_id=auth.user.id, tenant_id=require_active_tenant_id(auth)
    )
    rows = (
        db.execute(
            select(SubscriptionInvoice)
            .where(SubscriptionInvoice.tenant_id == tenant.id)
            .order_by(SubscriptionInvoice.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(i.id),
            "invoice_number": i.invoice_number,
            "total_amount": str(i.total_amount),
            "paid_amount": str(i.paid_amount),
            "status": i.status,
        }
        for i in rows
    ]


@router.get("/usage")
def get_usage(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tenant, _ = resolve_authorized_tenant(
        db, user_id=auth.user.id, tenant_id=require_active_tenant_id(auth)
    )
    rows = (
        db.execute(select(TenantUsageAggregate).where(TenantUsageAggregate.tenant_id == tenant.id))
        .scalars()
        .all()
    )
    return [
        {
            "period_label": r.period_label,
            "metric_key": r.metric_key,
            "total_quantity": r.total_quantity,
        }
        for r in rows
    ]


@router.post("/custom-domains", status_code=status.HTTP_201_CREATED)
def post_custom_domain(
    payload: sub_svc.DomainAddIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tenant, _ = resolve_authorized_tenant(
        db, user_id=auth.user.id, tenant_id=require_active_tenant_id(auth)
    )
    dom, txt_record = sub_svc.register_custom_domain(
        db, tenant_id=tenant.id, hostname=payload.hostname
    )
    return {
        "id": str(dom.id),
        "hostname": dom.hostname,
        "dns_verified": dom.dns_verified,
        "tls_status": dom.tls_status,
        "dns_txt_verification_value": txt_record,
    }


@router.get("/custom-domains")
def list_custom_domains(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tenant, _ = resolve_authorized_tenant(
        db, user_id=auth.user.id, tenant_id=require_active_tenant_id(auth)
    )
    rows = (
        db.execute(select(TenantCustomDomain).where(TenantCustomDomain.tenant_id == tenant.id))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(d.id),
            "hostname": d.hostname,
            "dns_verified": d.dns_verified,
            "tls_status": d.tls_status,
        }
        for d in rows
    ]


@webhook_router.post("/{provider}")
async def payment_webhook(
    provider: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    x_webhook_signature: str | None = Header(default=None),
    x_event_id: str | None = Header(default=None),
) -> dict[str, Any]:
    raw = await request.body()
    evt_id = x_event_id or str(uuid.uuid4())
    # Never hardcode production secrets; unconfigured adapters fail closed.
    return sub_svc.process_payment_webhook(
        db,
        provider=provider.lower(),
        external_event_id=evt_id,
        raw_body=raw,
        signature=x_webhook_signature,
        secret=None,
    )
