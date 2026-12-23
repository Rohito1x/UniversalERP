"""Phase 9D marketing campaigns, attribution, email lists, consent & unsubscribe enforcement."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.crm.adapters import UnconfiguredEmailAdapter
from app.crm.automation_service import record_crm_audit
from app.crm.engagement_models import (
    CrmCampaignAttribution,
    CrmCommunicationLog,
    CrmEmailCampaign,
    CrmEmailList,
    CrmEmailSubscription,
    CrmEmailSuppression,
    CrmMarketingCampaign,
    CrmSettings,
)


class CampaignCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    campaign_type: str = Field(default="email", max_length=32)
    objective: str | None = None
    target_audience: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    budget: Decimal = Field(default=Decimal("0"), ge=0)
    actual_spend: Decimal = Field(default=Decimal("0"), ge=0)
    currency: str = "NPR"


class EmailListCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=140)
    description: str | None = None
    segment_id: uuid.UUID | None = None


class EmailSubscribeRequest(BaseModel):
    email_list_id: uuid.UUID
    email: str = Field(..., min_length=5, max_length=320)
    customer_id: uuid.UUID | None = None
    consent_source: str = "explicit_opt_in"


class EmailCampaignCreate(BaseModel):
    campaign_id: uuid.UUID | None = None
    email_list_id: uuid.UUID
    subject: str = Field(..., min_length=2, max_length=240)
    body_html: str = Field(..., min_length=5)


def compute_campaign_roi(attributed_revenue: Decimal, actual_spend: Decimal) -> Decimal:
    if actual_spend <= ZERO:
        return ZERO
    return round_money(((attributed_revenue - actual_spend) * Decimal("100")) / actual_spend)


def create_campaign(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: CampaignCreate,
) -> CrmMarketingCampaign:
    c = CrmMarketingCampaign(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        campaign_type=payload.campaign_type,
        objective=payload.objective,
        target_audience=payload.target_audience,
        start_date=payload.start_date,
        end_date=payload.end_date,
        budget=round_money(payload.budget),
        actual_spend=round_money(payload.actual_spend),
        currency=payload.currency,
        owner_user_id=actor_user_id,
    )
    session.add(c)
    session.flush()
    session.refresh(c)
    session.commit()
    return c


def get_campaign_performance(session: Session, tenant_id: uuid.UUID) -> list[dict[str, Any]]:
    camps = (
        session.execute(
            select(CrmMarketingCampaign)
            .where(CrmMarketingCampaign.tenant_id == tenant_id)
            .order_by(CrmMarketingCampaign.created_at.desc())
        )
        .scalars()
        .all()
    )
    out: list[dict[str, Any]] = []
    for c in camps:
        leads_gen = (
            session.scalar(
                select(func.count(CrmCampaignAttribution.id)).where(
                    CrmCampaignAttribution.tenant_id == tenant_id,
                    CrmCampaignAttribution.campaign_id == c.id,
                    CrmCampaignAttribution.lead_id.is_not(None),
                )
            )
            or 0
        )
        rev = session.scalar(
            select(func.coalesce(func.sum(CrmCampaignAttribution.attributed_revenue), 0)).where(
                CrmCampaignAttribution.tenant_id == tenant_id,
                CrmCampaignAttribution.campaign_id == c.id,
            )
        )
        rev_dec = round_money(Decimal(str(rev or 0)))
        roi = compute_campaign_roi(rev_dec, c.actual_spend)
        out.append(
            {
                "id": str(c.id),
                "name": c.name,
                "campaign_type": c.campaign_type,
                "status": c.status,
                "budget": str(c.budget),
                "actual_spend": str(c.actual_spend),
                "leads_generated": int(leads_gen),
                "attributed_revenue": str(rev_dec),
                "roi_percent": str(roi),
            }
        )
    return out


def create_email_list(
    session: Session, *, tenant_id: uuid.UUID, payload: EmailListCreate
) -> CrmEmailList:
    lst = CrmEmailList(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        description=payload.description,
        segment_id=payload.segment_id,
    )
    session.add(lst)
    session.flush()
    session.refresh(lst)
    session.commit()
    return lst


def subscribe_email(
    session: Session, *, tenant_id: uuid.UUID, payload: EmailSubscribeRequest
) -> tuple[CrmEmailSubscription, str]:
    email_norm = payload.email.strip().lower()
    suppressed = session.execute(
        select(CrmEmailSuppression.id).where(
            CrmEmailSuppression.tenant_id == tenant_id,
            func.lower(CrmEmailSuppression.email) == email_norm,
        )
    ).first()
    if suppressed is not None:
        raise AppError(
            code="EMAIL_SUPPRESSED",
            message="Email address is on the suppression/unsubscribe list.",
            status_code=409,
        )
    raw_token = secrets.token_urlsafe(24)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    sub = CrmEmailSubscription(
        tenant_id=tenant_id,
        email_list_id=payload.email_list_id,
        customer_id=payload.customer_id,
        email=email_norm,
        consent_source=payload.consent_source,
        status="subscribed",
        unsubscribe_token_hash=token_hash,
    )
    session.add(sub)
    session.flush()
    session.refresh(sub)
    session.commit()
    return sub, raw_token


def unsubscribe_email(
    session: Session, *, tenant_id: uuid.UUID, email: str, reason: str = "unsubscribe"
) -> dict[str, str]:
    email_norm = email.strip().lower()
    subs = (
        session.execute(
            select(CrmEmailSubscription).where(
                CrmEmailSubscription.tenant_id == tenant_id,
                func.lower(CrmEmailSubscription.email) == email_norm,
            )
        )
        .scalars()
        .all()
    )
    now = datetime.now(tz=UTC)
    for s in subs:
        s.status = "unsubscribed"
        s.unsubscribed_at = now
    exists = session.execute(
        select(CrmEmailSuppression.id).where(
            CrmEmailSuppression.tenant_id == tenant_id,
            func.lower(CrmEmailSuppression.email) == email_norm,
        )
    ).first()
    if exists is None:
        session.add(CrmEmailSuppression(tenant_id=tenant_id, email=email_norm, reason=reason))
    session.flush()
    session.commit()
    return {"status": "unsubscribed", "email": email_norm}


def send_email_campaign(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: EmailCampaignCreate,
) -> CrmEmailCampaign:
    """Queue email campaign respecting consent, suppression list, rate cap & provider adapter."""
    settings = session.execute(
        select(CrmSettings).where(CrmSettings.tenant_id == tenant_id)
    ).scalar_one_or_none()
    rate_cap = settings.email_hourly_rate_limit if settings else 100

    suppressed_emails = {
        e.lower()
        for e in session.execute(
            select(CrmEmailSuppression.email).where(CrmEmailSuppression.tenant_id == tenant_id)
        )
        .scalars()
        .all()
    }
    subs = (
        session.execute(
            select(CrmEmailSubscription).where(
                CrmEmailSubscription.tenant_id == tenant_id,
                CrmEmailSubscription.email_list_id == payload.email_list_id,
                CrmEmailSubscription.status == "subscribed",
            )
        )
        .scalars()
        .all()
    )
    adapter = UnconfiguredEmailAdapter()
    queued = 0
    skipped_suppressed = 0
    for sub in subs[:rate_cap]:
        if sub.email.lower() in suppressed_emails:
            skipped_suppressed += 1
            continue
        res = adapter.send_email(
            recipient=sub.email,
            subject=payload.subject,
            body_html=payload.body_html,
            body_text=payload.subject,
            headers={"List-Unsubscribe": "<unsubscribe>"},
        )
        session.add(
            CrmCommunicationLog(
                tenant_id=tenant_id,
                channel="email",
                direction="outbound",
                recipient=sub.email,
                subject=payload.subject,
                body_preview=payload.body_html[:300],
                delivery_status=res.status,
                provider_name=res.provider_name,
                customer_id=sub.customer_id,
                created_by=actor_user_id,
            )
        )
        queued += 1

    camp = CrmEmailCampaign(
        tenant_id=tenant_id,
        campaign_id=payload.campaign_id,
        email_list_id=payload.email_list_id,
        subject=payload.subject,
        body_html=payload.body_html,
        status="provider_unconfigured" if queued else "skipped_all",
        sent_count=queued,
        suppressed_count=skipped_suppressed,
        delivered_count=0,  # Never fabricate delivery confirmations
    )
    session.add(camp)
    session.flush()
    record_crm_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="email_campaign.executed",
        resource_type="email_campaign",
        resource_id=str(camp.id),
        details={"queued": queued, "suppressed_skipped": skipped_suppressed},
    )
    session.refresh(camp)
    session.commit()
    return camp
