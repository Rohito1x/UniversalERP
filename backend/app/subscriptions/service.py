"""Phase 13 SaaS subscription billing, entitlements, usage, domains & payment services."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.subscriptions.models import (
    PaymentWebhookEvent,
    SubscriptionEntitlement,
    SubscriptionHistory,
    SubscriptionInvoice,
    SubscriptionInvoiceItem,
    SubscriptionPayment,
    SubscriptionPlan,
    SubscriptionPlanFeature,
    SubscriptionRefund,
    TenantCustomDomain,
    TenantLifecycleEvent,
    TenantSubscription,
    TenantUsageAggregate,
    TenantUsageRecord,
    TrialRecord,
)
from app.subscriptions.payment_adapters import (
    SUPPORTED_PROVIDERS,
    UnconfiguredGatewayAdapter,
    verify_payment_amount_match,
)

# ---------------------------------------------------------------------------
# Pure Billing & Revenue Helpers (unit-testable)
# ---------------------------------------------------------------------------


def compute_mrr_from_subscriptions(
    rows: list[tuple[Decimal, Decimal, str]],
) -> Decimal:
    """Compute MRR strictly from active paid subscriptions (monthly_price, annual_price, cycle)."""
    total = ZERO
    for monthly_price, annual_price, cycle in rows:
        if cycle == "annual":
            total += round_money(Decimal(str(annual_price)) / Decimal("12"))
        elif cycle == "quarterly" or cycle == "half_yearly":
            total += round_money(Decimal(str(monthly_price)))
        else:
            total += round_money(Decimal(str(monthly_price)))
    return round_money(total)


def check_quota_allowed(current_used: int, limit_value: int | None, add_qty: int = 1) -> bool:
    """Return False if incrementing usage would exceed plan limit (None = unlimited)."""
    if limit_value is None:
        return True
    return (current_used + add_qty) <= limit_value


def period_days_for_cycle(cycle: str) -> int:
    return {
        "monthly": 30,
        "quarterly": 90,
        "half_yearly": 180,
        "annual": 365,
    }.get(cycle, 30)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class PlanFeatureIn(BaseModel):
    feature_key: str = Field(..., min_length=2, max_length=64)
    limit_value: int | None = Field(default=None, ge=0)
    is_enabled: bool = True


class PlanCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=48)
    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = None
    monthly_price: Decimal = Field(default=Decimal("0"), ge=0)
    annual_price: Decimal = Field(default=Decimal("0"), ge=0)
    currency: str = "NPR"
    trial_days: int = Field(default=14, ge=0, le=365)
    features: list[PlanFeatureIn] = Field(default_factory=list)


class SubscribeIn(BaseModel):
    plan_id: uuid.UUID
    billing_cycle: str = Field(
        default="monthly", pattern="^(monthly|quarterly|half_yearly|annual|custom)$"
    )
    start_trial: bool = False


class RecordPaymentIn(BaseModel):
    invoice_id: uuid.UUID
    provider: str = Field(default="manual")
    idempotency_key: str = Field(..., min_length=3, max_length=160)
    amount: Decimal = Field(..., gt=0)
    provider_ref: str | None = None
    is_recurring: bool = True


class RefundRequestIn(BaseModel):
    payment_id: uuid.UUID
    amount: Decimal = Field(..., gt=0)
    reason: str = Field(..., min_length=3, max_length=240)


class UsageEventIn(BaseModel):
    metric_key: str = Field(..., min_length=2, max_length=64)
    quantity: int = Field(default=1, ge=1)
    idempotency_key: str = Field(..., min_length=3, max_length=160)


class DomainAddIn(BaseModel):
    hostname: str = Field(..., min_length=4, max_length=200)


# ---------------------------------------------------------------------------
# Plans & Entitlement Sync
# ---------------------------------------------------------------------------


def create_plan(session: Session, payload: PlanCreate) -> SubscriptionPlan:
    plan = SubscriptionPlan(
        code=payload.code.strip().lower(),
        name=payload.name.strip(),
        description=payload.description,
        monthly_price=round_money(payload.monthly_price),
        annual_price=round_money(payload.annual_price),
        currency=payload.currency.upper(),
        trial_days=payload.trial_days,
    )
    session.add(plan)
    session.flush()
    for f in payload.features:
        session.add(
            SubscriptionPlanFeature(
                plan_id=plan.id,
                feature_key=f.feature_key.strip().lower(),
                limit_value=f.limit_value,
                is_enabled=f.is_enabled,
            )
        )
    session.flush()
    session.refresh(plan)
    session.commit()
    return plan


def sync_tenant_entitlements(session: Session, *, tenant_id: uuid.UUID, plan_id: uuid.UUID) -> None:
    feats = (
        session.execute(
            select(SubscriptionPlanFeature).where(SubscriptionPlanFeature.plan_id == plan_id)
        )
        .scalars()
        .all()
    )
    for f in feats:
        existing = session.execute(
            select(SubscriptionEntitlement).where(
                SubscriptionEntitlement.tenant_id == tenant_id,
                SubscriptionEntitlement.feature_key == f.feature_key,
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                SubscriptionEntitlement(
                    tenant_id=tenant_id,
                    feature_key=f.feature_key,
                    limit_value=f.limit_value,
                    is_enabled=f.is_enabled,
                )
            )
        else:
            existing.limit_value = f.limit_value
            existing.is_enabled = f.is_enabled


def activate_or_change_subscription(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    payload: SubscribeIn,
) -> tuple[TenantSubscription, SubscriptionInvoice | None]:
    plan = session.get(SubscriptionPlan, payload.plan_id)
    if plan is None or not plan.is_active:
        raise AppError(
            code="PLAN_NOT_FOUND", message="Subscription plan not found.", status_code=404
        )

    now = datetime.now(tz=UTC)
    period_days = period_days_for_cycle(payload.billing_cycle)
    existing = session.execute(
        select(TenantSubscription)
        .where(TenantSubscription.tenant_id == tenant_id)
        .order_by(TenantSubscription.started_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    prev_plan_id = existing.plan_id if existing else None

    if existing is None:
        sub = TenantSubscription(
            tenant_id=tenant_id,
            plan_id=plan.id,
            billing_cycle=payload.billing_cycle,
            status="trial" if payload.start_trial else "active",
            started_at=now,
            current_period_start=now,
            current_period_end=now
            + timedelta(days=plan.trial_days if payload.start_trial else period_days),
            trial_ends_at=now + timedelta(days=plan.trial_days) if payload.start_trial else None,
        )
        session.add(sub)
        session.flush()
        event_type = "trial_started" if payload.start_trial else "activated"
        if payload.start_trial:
            session.add(
                TrialRecord(
                    tenant_id=tenant_id,
                    plan_id=plan.id,
                    starts_at=now,
                    ends_at=now + timedelta(days=plan.trial_days),
                )
            )
    else:
        existing.plan_id = plan.id
        existing.billing_cycle = payload.billing_cycle
        existing.status = "active"
        existing.current_period_start = now
        existing.current_period_end = now + timedelta(days=period_days)
        sub = existing
        event_type = "plan_changed"

    sync_tenant_entitlements(session, tenant_id=tenant_id, plan_id=plan.id)
    session.add(
        SubscriptionHistory(
            tenant_id=tenant_id,
            subscription_id=sub.id,
            event_type=event_type,
            previous_plan_id=prev_plan_id,
            new_plan_id=plan.id,
            actor_user_id=actor_user_id,
        )
    )

    invoice: SubscriptionInvoice | None = None
    price = plan.annual_price if payload.billing_cycle == "annual" else plan.monthly_price
    if not payload.start_trial and price > ZERO:
        inv_num = f"SINV-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        invoice = SubscriptionInvoice(
            tenant_id=tenant_id,
            subscription_id=sub.id,
            invoice_number=inv_num,
            issue_date=date.today(),
            due_date=date.today() + timedelta(days=15),
            currency=plan.currency,
            subtotal=round_money(price),
            tax_amount=ZERO,
            total_amount=round_money(price),
            status="unpaid",
        )
        session.add(invoice)
        session.flush()
        session.add(
            SubscriptionInvoiceItem(
                tenant_id=tenant_id,
                invoice_id=invoice.id,
                description=f"{plan.name} ({payload.billing_cycle})",
                quantity=Decimal("1.00"),
                unit_price=round_money(price),
                line_total=round_money(price),
            )
        )

    session.flush()
    session.refresh(sub)
    if invoice is not None:
        session.refresh(invoice)
    session.commit()
    return sub, invoice


def cancel_subscription(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID | None, reason: str
) -> TenantSubscription:
    """Cancel subscription WITHOUT deleting any tenant business data."""
    sub = session.execute(
        select(TenantSubscription)
        .where(TenantSubscription.tenant_id == tenant_id)
        .order_by(TenantSubscription.started_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if sub is None:
        raise AppError(
            code="SUBSCRIPTION_NOT_FOUND", message="No subscription found.", status_code=404
        )
    sub.status = "cancelled"
    sub.cancelled_at = datetime.now(tz=UTC)
    session.add(
        SubscriptionHistory(
            tenant_id=tenant_id,
            subscription_id=sub.id,
            event_type="cancelled",
            previous_plan_id=sub.plan_id,
            reason=reason[:240],
            actor_user_id=actor_user_id,
        )
    )
    session.add(
        TenantLifecycleEvent(
            tenant_id=tenant_id,
            event_type="subscription_cancelled",
            reason=reason[:280],
            actor_user_id=actor_user_id,
        )
    )
    session.flush()
    session.refresh(sub)
    session.commit()
    return sub


# ---------------------------------------------------------------------------
# Idempotent Payments, Webhook Verification & Refunds
# ---------------------------------------------------------------------------


def record_subscription_payment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    payload: RecordPaymentIn,
    server_verified: bool = False,
) -> tuple[SubscriptionPayment, bool]:
    existing = session.execute(
        select(SubscriptionPayment).where(
            SubscriptionPayment.idempotency_key == payload.idempotency_key
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, True

    inv = session.get(SubscriptionInvoice, payload.invoice_id)
    if inv is None or inv.tenant_id != tenant_id:
        raise AppError(
            code="INVOICE_NOT_FOUND", message="Subscription invoice not found.", status_code=404
        )
    if not verify_payment_amount_match(
        inv.total_amount - inv.paid_amount, payload.amount
    ) and payload.amount > (inv.total_amount - inv.paid_amount):
        raise AppError(
            code="AMOUNT_EXCEEDS_DUE", message="Payment exceeds invoice balance.", status_code=400
        )

    pay_status = "succeeded" if server_verified else "pending"
    pay = SubscriptionPayment(
        tenant_id=tenant_id,
        invoice_id=inv.id,
        provider=payload.provider,
        provider_ref=payload.provider_ref,
        idempotency_key=payload.idempotency_key,
        amount=round_money(payload.amount),
        currency=inv.currency,
        is_recurring=payload.is_recurring,
        status=pay_status,
        paid_at=datetime.now(tz=UTC) if server_verified else None,
    )
    session.add(pay)
    if server_verified:
        inv.paid_amount = round_money(inv.paid_amount + pay.amount)
        inv.status = "paid" if inv.paid_amount >= inv.total_amount else "partially_paid"
    session.flush()
    session.refresh(pay)
    session.commit()
    return pay, False


def process_payment_webhook(
    session: Session,
    *,
    provider: str,
    external_event_id: str,
    raw_body: bytes,
    signature: str | None,
    secret: str | None,
) -> dict[str, Any]:
    if provider not in SUPPORTED_PROVIDERS:
        raise AppError(
            code="UNSUPPORTED_PROVIDER", message="Unsupported provider.", status_code=400
        )
    dup = session.execute(
        select(PaymentWebhookEvent).where(
            PaymentWebhookEvent.provider == provider,
            PaymentWebhookEvent.external_event_id == external_event_id,
        )
    ).scalar_one_or_none()
    if dup is not None:
        return {"status": "duplicate_ignored"}

    res = UnconfiguredGatewayAdapter(provider).verify_webhook(
        raw_body=raw_body, signature=signature, secret=secret
    )
    evt = PaymentWebhookEvent(
        provider=provider,
        external_event_id=external_event_id,
        signature_valid=res.verified,
        processed_status=res.status,
    )
    session.add(evt)
    session.flush()
    session.commit()
    return {"status": res.status, "signature_valid": res.verified, "detail": res.detail}


def request_refund(
    session: Session, *, tenant_id: uuid.UUID, payload: RefundRequestIn
) -> SubscriptionRefund:
    """Create refund request; NEVER marks completed before provider confirmation."""
    pay = session.get(SubscriptionPayment, payload.payment_id)
    if pay is None or pay.tenant_id != tenant_id:
        raise AppError(code="PAYMENT_NOT_FOUND", message="Payment not found.", status_code=404)
    if payload.amount > pay.amount:
        raise AppError(
            code="REFUND_EXCEEDS_PAYMENT", message="Refund exceeds payment.", status_code=400
        )
    ref = SubscriptionRefund(
        tenant_id=tenant_id,
        payment_id=pay.id,
        amount=round_money(payload.amount),
        reason=payload.reason.strip(),
        status="requested",
    )
    session.add(ref)
    session.flush()
    session.refresh(ref)
    session.commit()
    return ref


# ---------------------------------------------------------------------------
# Idempotent Usage Tracking & Custom Domain Verification Foundation
# ---------------------------------------------------------------------------


def record_usage_event(
    session: Session, *, tenant_id: uuid.UUID, payload: UsageEventIn
) -> tuple[bool, int]:
    """Idempotently record usage & check against plan entitlement."""
    dup = session.execute(
        select(TenantUsageRecord.id).where(
            TenantUsageRecord.tenant_id == tenant_id,
            TenantUsageRecord.idempotency_key == payload.idempotency_key,
        )
    ).first()
    period_label = date.today().strftime("%Y-%m")
    agg = session.execute(
        select(TenantUsageAggregate).where(
            TenantUsageAggregate.tenant_id == tenant_id,
            TenantUsageAggregate.period_label == period_label,
            TenantUsageAggregate.metric_key == payload.metric_key,
        )
    ).scalar_one_or_none()
    current_used = agg.total_quantity if agg else 0
    if dup is not None:
        return True, current_used

    ent = session.execute(
        select(SubscriptionEntitlement).where(
            SubscriptionEntitlement.tenant_id == tenant_id,
            SubscriptionEntitlement.feature_key == payload.metric_key,
        )
    ).scalar_one_or_none()
    if ent is not None and not check_quota_allowed(current_used, ent.limit_value, payload.quantity):
        raise AppError(
            code="QUOTA_EXCEEDED",
            message=f"Usage quota exceeded for '{payload.metric_key}'.",
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
        )

    session.add(
        TenantUsageRecord(
            tenant_id=tenant_id,
            metric_key=payload.metric_key,
            quantity=payload.quantity,
            idempotency_key=payload.idempotency_key,
        )
    )
    if agg is None:
        agg = TenantUsageAggregate(
            tenant_id=tenant_id,
            period_label=period_label,
            metric_key=payload.metric_key,
            total_quantity=payload.quantity,
        )
        session.add(agg)
    else:
        agg.total_quantity += payload.quantity
    session.flush()
    new_total = agg.total_quantity
    session.commit()
    return False, new_total


def register_custom_domain(
    session: Session, *, tenant_id: uuid.UUID, hostname: str
) -> tuple[TenantCustomDomain, str]:
    """Register domain pending DNS ownership verification (NEVER active before DNS+TLS)."""
    host = hostname.strip().lower()
    raw_token = f"erp-verify={secrets.token_hex(16)}"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    dom = TenantCustomDomain(
        tenant_id=tenant_id,
        hostname=host,
        verification_token_hash=token_hash,
        dns_verified=False,
        tls_status="pending_dns_verification",
    )
    session.add(dom)
    session.flush()
    session.refresh(dom)
    session.commit()
    return dom, raw_token
