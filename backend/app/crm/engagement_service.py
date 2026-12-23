"""Phase 9A/9B/9C CRM service: dashboard, leads, capture forms, scoring, pipelines, Customer 360."""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.accounting.models import CustomerPayment
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.core.sequences import next_document_number
from app.crm.adapters import UnconfiguredCalendarAdapter, UnconfiguredCaptchaVerifier
from app.crm.automation_service import emit_automation_event, record_crm_audit
from app.crm.engagement_models import (
    CrmActivity,
    CrmCampaignAttribution,
    CrmCommunicationLog,
    CrmCommunicationTemplate,
    CrmCustomerContact,
    CrmCustomerTag,
    CrmCustomerTagAssignment,
    CrmLead,
    CrmLeadAssignment,
    CrmLeadCaptureForm,
    CrmLeadFormSubmission,
    CrmLeadScoreHistory,
    CrmLeadScoringRule,
    CrmLeadSource,
    CrmMeeting,
    CrmOpportunity,
    CrmOpportunityStageHistory,
    CrmPipeline,
    CrmPipelineStage,
    CrmSettings,
    CrmSupportTicket,
    CrmTask,
    CrmTaskComment,
)
from app.crm.models import Customer, CustomerAddress
from app.hr.models import InAppNotification
from app.invoicing.models import CustomerInvoice
from app.sales.models import Order, Quotation
from app.sales.schemas import QuotationCreate, SalesLineIn
from app.sales.service import create_quotation
from app.tenants.models import TenantUser

DEFAULT_LEAD_SOURCES = (
    ("website", "Website enquiry", "web"),
    ("facebook", "Facebook", "social"),
    ("instagram", "Instagram", "social"),
    ("whatsapp", "WhatsApp", "messaging"),
    ("google_ads", "Google Ads", "paid"),
    ("referral", "Referral", "referral"),
    ("phone", "Phone call", "phone"),
    ("email", "Email", "email"),
    ("walk_in", "Walk-in", "offline"),
    ("manual", "Manual entry", "manual"),
)

DEFAULT_PIPELINE_STAGES = (
    ("New", 1, Decimal("10.00"), False, False),
    ("Contacted", 2, Decimal("20.00"), False, False),
    ("Qualified", 3, Decimal("35.00"), False, False),
    ("Requirement Analysis", 4, Decimal("50.00"), False, False),
    ("Proposal Sent", 5, Decimal("65.00"), False, False),
    ("Negotiation", 6, Decimal("80.00"), False, False),
    ("Won", 7, Decimal("100.00"), True, False),
    ("Lost", 8, Decimal("0.00"), False, True),
)


# ---------------------------------------------------------------------------
# Pure Helpers (unit-testable)
# ---------------------------------------------------------------------------


def normalize_contact_phone(phone: str | None) -> str | None:
    """Normalize Nepal (+977 / 10-digit mobile) and international phone numbers."""
    if not phone:
        return None
    digits = re.sub(r"[^\d]", "", phone)
    if not digits:
        return None
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10 and digits.startswith("9"):
        return f"977{digits}"
    return digits


def calculate_lead_score(
    lead_data: dict[str, Any], rules: list[CrmLeadScoringRule]
) -> tuple[int, list[str]]:
    """Compute declarative lead score from tenant rules (never implies guaranteed intent)."""
    total = 0
    matched: list[str] = []
    for rule in rules:
        if not rule.is_active:
            continue
        actual = lead_data.get(rule.field_name)
        if actual is None:
            continue
        ok = False
        if rule.operator == "eq":
            ok = str(actual).strip().lower() == rule.expected_value.strip().lower()
        elif rule.operator == "contains":
            ok = rule.expected_value.strip().lower() in str(actual).strip().lower()
        elif rule.operator == "gte":
            try:
                ok = Decimal(str(actual)) >= Decimal(rule.expected_value)
            except Exception:
                ok = False
        if ok:
            total += int(rule.points)
            matched.append(rule.name)
    return max(0, total), matched


def calculate_weighted_pipeline_value(value: Decimal, probability: Decimal) -> Decimal:
    """Strict Decimal weighted pipeline calculation: value * (probability / 100)."""
    return round_money((Decimal(str(value)) * Decimal(str(probability))) / Decimal("100"))


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------


class LeadCreate(BaseModel):
    lead_name: str = Field(..., min_length=2, max_length=200)
    company_name: str | None = Field(default=None, max_length=200)
    contact_person: str | None = Field(default=None, max_length=160)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=40)
    whatsapp_number: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=300)
    location: str | None = Field(default=None, max_length=120)
    country: str = Field(default="NP", max_length=80)
    industry: str | None = Field(default=None, max_length=100)
    source_name: str | None = Field(default="Manual entry", max_length=80)
    campaign_id: uuid.UUID | None = None
    product_interest: str | None = Field(default=None, max_length=200)
    estimated_budget: Decimal = Field(default=Decimal("0"), ge=0)
    currency: str = Field(default="NPR", max_length=8)
    expected_purchase_date: date | None = None
    owner_user_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    priority: str = Field(default="medium", pattern="^(low|medium|high|urgent)$")
    notes: str | None = None


class LeadFormCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    public_slug: str = Field(..., min_length=3, max_length=80, pattern="^[a-z0-9-]+$")
    description: str | None = None
    fields_schema: list[dict[str, Any]] = Field(default_factory=list)
    default_source_name: str = "Website enquiry"
    default_owner_user_id: uuid.UUID | None = None
    require_captcha: bool = False


class PublicLeadSubmission(BaseModel):
    lead_name: str = Field(..., min_length=2, max_length=200)
    company_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)
    website_hp: str | None = None  # Honeypot anti-spam field (must stay empty)
    captcha_token: str | None = None


class ScoringRuleCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=140)
    field_name: str = Field(..., max_length=64)
    operator: str = Field(default="eq", pattern="^(eq|contains|gte)$")
    expected_value: str = Field(..., max_length=200)
    points: int = Field(default=10, ge=-100, le=500)


class PipelineCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=48)
    name: str = Field(..., min_length=2, max_length=120)
    business_type: str | None = None
    is_default: bool = False


class OpportunityCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    pipeline_id: uuid.UUID
    stage_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    campaign_id: uuid.UUID | None = None
    owner_user_id: uuid.UUID | None = None
    value: Decimal = Field(default=Decimal("0"), ge=0)
    currency: str = "NPR"
    probability: Decimal | None = Field(default=None, ge=0, le=100)
    expected_close_date: date | None = None
    competitor_info: str | None = None
    notes: str | None = None


class ActivityCreate(BaseModel):
    activity_type: str = Field(..., max_length=32)
    title: str = Field(..., min_length=2, max_length=200)
    description: str | None = None
    occurred_at: datetime | None = None
    lead_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    is_completed: bool = False


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    description: str | None = None
    due_at: datetime | None = None
    priority: str = Field(default="medium", pattern="^(low|medium|high|urgent)$")
    recurrence_rule: str | None = None
    assigned_user_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None


class MeetingCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    agenda: str | None = None
    starts_at: datetime
    ends_at: datetime
    timezone: str = "Asia/Kathmandu"
    location: str | None = None
    online_url: str | None = None
    participants: list[str] = Field(default_factory=list)
    lead_id: uuid.UUID | None = None
    customer_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None


class CommTemplateCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=160)
    channel: str = Field(..., pattern="^(email|sms|whatsapp|in_app)$")
    subject: str | None = None
    body_html: str | None = None
    body_text: str = Field(..., min_length=1)


# ---------------------------------------------------------------------------
# Settings, Sources & Dashboard
# ---------------------------------------------------------------------------


def ensure_crm_settings(session: Session, tenant_id: uuid.UUID) -> CrmSettings:
    row = session.execute(
        select(CrmSettings).where(CrmSettings.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if row is None:
        row = CrmSettings(tenant_id=tenant_id)
        session.add(row)
        session.flush()
    return row


def ensure_default_sources(session: Session, tenant_id: uuid.UUID) -> list[CrmLeadSource]:
    existing = (
        session.execute(select(CrmLeadSource).where(CrmLeadSource.tenant_id == tenant_id))
        .scalars()
        .all()
    )
    if existing:
        return list(existing)
    created: list[CrmLeadSource] = []
    for code, name, channel in DEFAULT_LEAD_SOURCES:
        s = CrmLeadSource(tenant_id=tenant_id, code=code, name=name, channel_type=channel)
        session.add(s)
        created.append(s)
    session.flush()
    session.commit()
    return created


def get_crm_dashboard(
    session: Session, tenant_id: uuid.UUID, owner_user_id: uuid.UUID | None = None
) -> dict[str, Any]:
    lead_q = select(CrmLead.status, func.count(CrmLead.id)).where(CrmLead.tenant_id == tenant_id)
    opp_q = select(
        CrmOpportunity.status,
        func.count(CrmOpportunity.id),
        func.coalesce(func.sum(CrmOpportunity.value), 0),
        func.coalesce(func.sum(CrmOpportunity.weighted_value), 0),
    ).where(CrmOpportunity.tenant_id == tenant_id)
    if owner_user_id is not None:
        lead_q = lead_q.where(CrmLead.owner_user_id == owner_user_id)
        opp_q = opp_q.where(CrmOpportunity.owner_user_id == owner_user_id)

    lead_counts = {r[0]: int(r[1]) for r in session.execute(lead_q.group_by(CrmLead.status)).all()}
    total_leads = sum(lead_counts.values())
    converted = lead_counts.get("converted", 0)
    conv_rate = (
        round_money((Decimal(converted) * Decimal("100")) / Decimal(total_leads))
        if total_leads
        else ZERO
    )

    opp_rows = session.execute(opp_q.group_by(CrmOpportunity.status)).all()
    opp_map = {r[0]: (int(r[1]), Decimal(str(r[2])), Decimal(str(r[3]))) for r in opp_rows}
    open_cnt, open_val, open_wt = opp_map.get("open", (0, ZERO, ZERO))
    won_cnt, won_val, _ = opp_map.get("won", (0, ZERO, ZERO))
    lost_cnt, _, _ = opp_map.get("lost", (0, ZERO, ZERO))

    pending_followups = (
        session.scalar(
            select(func.count(CrmTask.id)).where(
                CrmTask.tenant_id == tenant_id,
                CrmTask.status.in_(("open", "in_progress")),
            )
        )
        or 0
    )
    upcoming_meetings = (
        session.scalar(
            select(func.count(CrmMeeting.id)).where(
                CrmMeeting.tenant_id == tenant_id,
                CrmMeeting.status == "scheduled",
                CrmMeeting.starts_at >= datetime.now(tz=UTC),
            )
        )
        or 0
    )
    recent_acts = (
        session.execute(
            select(CrmActivity)
            .where(CrmActivity.tenant_id == tenant_id)
            .order_by(CrmActivity.occurred_at.desc())
            .limit(8)
        )
        .scalars()
        .all()
    )
    return {
        "total_leads": total_leads,
        "new_leads": lead_counts.get("new", 0),
        "qualified_leads": lead_counts.get("qualified", 0),
        "unqualified_leads": lead_counts.get("unqualified", 0),
        "active_opportunities": open_cnt,
        "won_opportunities": won_cnt,
        "lost_opportunities": lost_cnt,
        "total_pipeline_value": str(round_money(open_val)),
        "expected_revenue": str(round_money(open_wt)),
        "won_revenue": str(round_money(won_val)),
        "conversion_rate_percent": str(conv_rate),
        "pending_follow_ups": int(pending_followups),
        "upcoming_meetings": int(upcoming_meetings),
        "recent_activities": [
            {
                "id": str(a.id),
                "activity_type": a.activity_type,
                "title": a.title,
                "occurred_at": a.occurred_at.isoformat(),
            }
            for a in recent_acts
        ],
    }


# ---------------------------------------------------------------------------
# Leads, Duplicate Detection, Scoring, Assignment & Conversion
# ---------------------------------------------------------------------------


def _pick_round_robin_owner(session: Session, tenant_id: uuid.UUID) -> uuid.UUID | None:
    members = (
        session.execute(
            select(TenantUser.user_id)
            .where(TenantUser.tenant_id == tenant_id, TenantUser.membership_status == "active")
            .order_by(TenantUser.created_at.asc())
        )
        .scalars()
        .all()
    )
    if not members:
        return None
    settings = ensure_crm_settings(session, tenant_id)
    idx = settings.round_robin_cursor % len(members)
    settings.round_robin_cursor += 1
    return members[idx]


def create_lead(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    payload: LeadCreate,
    auto_assign: bool = False,
) -> tuple[CrmLead, list[str]]:
    settings = ensure_crm_settings(session, tenant_id)
    phone_norm = normalize_contact_phone(payload.phone)
    email_norm = payload.email.strip().lower() if payload.email else None

    dup_warnings: list[str] = []
    dup_of: uuid.UUID | None = None
    clauses = []
    if settings.duplicate_match_email and email_norm:
        clauses.append(func.lower(CrmLead.email) == email_norm)
    if settings.duplicate_match_phone and phone_norm:
        clauses.append(CrmLead.phone_normalized == phone_norm)
    if clauses:
        dups = (
            session.execute(
                select(CrmLead).where(CrmLead.tenant_id == tenant_id, or_(*clauses)).limit(5)
            )
            .scalars()
            .all()
        )
        if dups:
            dup_of = dups[0].id
            dup_warnings = [
                f"Potential duplicate lead: {d.lead_number} ({d.lead_name})" for d in dups
            ]

    owner_id = payload.owner_user_id
    if owner_id is None and (auto_assign or settings.auto_assign_mode == "round_robin"):
        owner_id = _pick_round_robin_owner(session, tenant_id)

    rules = (
        session.execute(
            select(CrmLeadScoringRule).where(
                CrmLeadScoringRule.tenant_id == tenant_id,
                CrmLeadScoringRule.is_active.is_(True),
            )
        )
        .scalars()
        .all()
    )
    score, matched = calculate_lead_score(payload.model_dump(), list(rules))

    lead_num = next_document_number(session, tenant_id=tenant_id, doc_type="crm_lead", prefix="LD")
    lead = CrmLead(
        tenant_id=tenant_id,
        lead_number=lead_num,
        lead_name=payload.lead_name.strip(),
        company_name=payload.company_name,
        contact_person=payload.contact_person,
        email=email_norm,
        phone=payload.phone,
        phone_normalized=phone_norm,
        whatsapp_number=payload.whatsapp_number,
        address=payload.address,
        location=payload.location,
        country=payload.country,
        industry=payload.industry,
        source_name=payload.source_name,
        campaign_id=payload.campaign_id,
        product_interest=payload.product_interest,
        estimated_budget=round_money(payload.estimated_budget),
        currency=payload.currency,
        expected_purchase_date=payload.expected_purchase_date,
        owner_user_id=owner_id,
        department_id=payload.department_id,
        priority=payload.priority,
        score=score,
        notes=payload.notes,
        duplicate_of_lead_id=dup_of,
        created_by=actor_user_id,
    )
    session.add(lead)
    session.flush()

    session.add(
        CrmLeadScoreHistory(
            tenant_id=tenant_id,
            lead_id=lead.id,
            previous_score=0,
            new_score=score,
            matched_rules=matched,
        )
    )
    if owner_id is not None:
        session.add(
            CrmLeadAssignment(
                tenant_id=tenant_id,
                lead_id=lead.id,
                assigned_to_user_id=owner_id,
                assigned_by_user_id=actor_user_id,
                assignment_mode="auto_round_robin" if payload.owner_user_id is None else "manual",
            )
        )
    if payload.campaign_id is not None:
        session.add(
            CrmCampaignAttribution(
                tenant_id=tenant_id,
                campaign_id=payload.campaign_id,
                lead_id=lead.id,
            )
        )
    record_crm_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="lead.created",
        resource_type="crm_lead",
        resource_id=str(lead.id),
        details={"lead_number": lead.lead_number, "score": score},
    )
    emit_automation_event(
        session,
        tenant_id=tenant_id,
        trigger_event="lead.created",
        event_data={
            "lead_id": str(lead.id),
            "source_name": lead.source_name,
            "priority": lead.priority,
            "owner_user_id": str(owner_id) if owner_id else None,
        },
        idempotency_key=f"lead.created:{lead.id}",
    )
    session.refresh(lead)
    session.commit()
    return lead, dup_warnings


def assign_lead(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    lead_id: uuid.UUID,
    assigned_to_user_id: uuid.UUID,
    reason: str | None = None,
) -> CrmLead:
    lead = session.get(CrmLead, lead_id)
    if lead is None or lead.tenant_id != tenant_id:
        raise AppError(code="LEAD_NOT_FOUND", message="Lead not found.", status_code=404)
    prev = lead.owner_user_id
    lead.owner_user_id = assigned_to_user_id
    session.add(
        CrmLeadAssignment(
            tenant_id=tenant_id,
            lead_id=lead.id,
            previous_owner_user_id=prev,
            assigned_to_user_id=assigned_to_user_id,
            assigned_by_user_id=actor_user_id,
            assignment_mode="manual",
            reason=reason,
        )
    )
    session.add(
        InAppNotification(
            tenant_id=tenant_id,
            recipient_user_id=assigned_to_user_id,
            event_type="crm.lead_assigned",
            title=f"Lead assigned: {lead.lead_number}",
            message=f"You were assigned lead '{lead.lead_name}'.",
        )
    )
    emit_automation_event(
        session,
        tenant_id=tenant_id,
        trigger_event="lead.assigned",
        event_data={"lead_id": str(lead.id), "owner_user_id": str(assigned_to_user_id)},
        idempotency_key=f"lead.assigned:{lead.id}:{assigned_to_user_id}",
    )
    session.flush()
    session.refresh(lead)
    session.commit()
    return lead


def convert_lead_to_customer_and_opportunity(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    lead_id: uuid.UUID,
    pipeline_id: uuid.UUID,
) -> dict[str, Any]:
    """Convert a lead into a Phase 5 Customer (reusing existing) + CRM Opportunity."""
    lead = session.get(CrmLead, lead_id)
    if lead is None or lead.tenant_id != tenant_id:
        raise AppError(code="LEAD_NOT_FOUND", message="Lead not found.", status_code=404)
    if lead.status == "converted":
        raise AppError(
            code="ALREADY_CONVERTED", message="Lead has already been converted.", status_code=409
        )
    cust: Customer | None = None
    if lead.email:
        cust = session.execute(
            select(Customer).where(
                Customer.tenant_id == tenant_id, func.lower(Customer.email) == lead.email.lower()
            )
        ).scalar_one_or_none()
    if cust is None:
        cust_code = next_document_number(
            session, tenant_id=tenant_id, doc_type="customer", prefix="CUS"
        )
        cust = Customer(
            tenant_id=tenant_id,
            customer_code=cust_code,
            customer_type="business" if lead.company_name else "individual",
            full_name=lead.company_name or lead.lead_name,
            contact_person=lead.contact_person or lead.lead_name,
            email=lead.email,
            phone=lead.phone,
            country=lead.country,
            notes=lead.notes,
        )
        session.add(cust)
        session.flush()

    stage = session.execute(
        select(CrmPipelineStage)
        .where(
            CrmPipelineStage.tenant_id == tenant_id,
            CrmPipelineStage.pipeline_id == pipeline_id,
        )
        .order_by(CrmPipelineStage.stage_order.asc())
        .limit(1)
    ).scalar_one_or_none()
    if stage is None:
        raise AppError(code="PIPELINE_EMPTY", message="Pipeline has no stages.", status_code=400)

    opp_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="crm_opportunity", prefix="OPP"
    )
    weighted = calculate_weighted_pipeline_value(lead.estimated_budget, stage.default_probability)
    opp = CrmOpportunity(
        tenant_id=tenant_id,
        opportunity_number=opp_num,
        title=f"{lead.company_name or lead.lead_name} — Deal",
        pipeline_id=pipeline_id,
        stage_id=stage.id,
        customer_id=cust.id,
        lead_id=lead.id,
        campaign_id=lead.campaign_id,
        owner_user_id=lead.owner_user_id or actor_user_id,
        value=lead.estimated_budget,
        currency=lead.currency,
        probability=stage.default_probability,
        weighted_value=weighted,
        expected_close_date=lead.expected_purchase_date,
    )
    session.add(opp)
    session.flush()
    session.add(
        CrmOpportunityStageHistory(
            tenant_id=tenant_id,
            opportunity_id=opp.id,
            from_stage_id=None,
            to_stage_id=stage.id,
            changed_by_user_id=actor_user_id,
            reason="Converted from lead",
        )
    )
    lead.status = "converted"
    lead.converted_customer_id = cust.id
    lead.converted_opportunity_id = opp.id
    record_crm_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="lead.converted",
        resource_type="crm_lead",
        resource_id=str(lead.id),
        details={"customer_id": str(cust.id), "opportunity_id": str(opp.id)},
    )
    session.flush()
    session.commit()
    return {
        "lead_id": str(lead.id),
        "customer_id": str(cust.id),
        "opportunity_id": str(opp.id),
        "opportunity_number": opp.opportunity_number,
    }


def submit_public_lead_form(
    session: Session,
    *,
    form: CrmLeadCaptureForm,
    payload: PublicLeadSubmission,
    source_ip: str | None,
) -> dict[str, Any]:
    """Accept an unauthenticated web enquiry safely without leaking private CRM data."""
    if payload.website_hp:
        raise AppError(code="SPAM_DETECTED", message="Submission rejected.", status_code=400)
    if form.require_captcha and not UnconfiguredCaptchaVerifier().verify_token(
        payload.captcha_token, remote_ip=source_ip
    ):
        raise AppError(
            code="CAPTCHA_UNCONFIGURED",
            message="Form CAPTCHA verification is enabled but no provider is configured.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    lead, _ = create_lead(
        session,
        tenant_id=form.tenant_id,
        actor_user_id=None,
        payload=LeadCreate(
            lead_name=payload.lead_name,
            company_name=payload.company_name,
            email=payload.email,
            phone=payload.phone,
            source_name=form.default_source_name,
            owner_user_id=form.default_owner_user_id,
            notes=payload.notes,
        ),
        auto_assign=form.default_owner_user_id is None,
    )
    ip_hash = hashlib.sha256((source_ip or "unknown").encode("utf-8")).hexdigest()[:32]
    session.add(
        CrmLeadFormSubmission(
            tenant_id=form.tenant_id,
            form_id=form.id,
            lead_id=lead.id,
            payload=payload.model_dump(exclude={"website_hp", "captcha_token"}),
            source_ip_hash=ip_hash,
        )
    )
    form.submission_count += 1
    session.flush()
    session.commit()
    return {"status": "received", "reference": lead.lead_number}


# ---------------------------------------------------------------------------
# Pipelines, Opportunities & Quotation Integration
# ---------------------------------------------------------------------------


def create_pipeline_with_defaults(
    session: Session, *, tenant_id: uuid.UUID, payload: PipelineCreate
) -> CrmPipeline:
    pipe = CrmPipeline(
        tenant_id=tenant_id,
        code=payload.code.strip().lower(),
        name=payload.name.strip(),
        business_type=payload.business_type,
        is_default=payload.is_default,
    )
    session.add(pipe)
    session.flush()
    for name, order, prob, is_won, is_lost in DEFAULT_PIPELINE_STAGES:
        session.add(
            CrmPipelineStage(
                tenant_id=tenant_id,
                pipeline_id=pipe.id,
                name=name,
                stage_order=order,
                default_probability=prob,
                is_won=is_won,
                is_lost=is_lost,
            )
        )
    session.flush()
    session.refresh(pipe)
    session.commit()
    return pipe


def create_opportunity(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: OpportunityCreate,
) -> CrmOpportunity:
    stage = (
        session.get(CrmPipelineStage, payload.stage_id)
        if payload.stage_id
        else session.execute(
            select(CrmPipelineStage)
            .where(
                CrmPipelineStage.tenant_id == tenant_id,
                CrmPipelineStage.pipeline_id == payload.pipeline_id,
            )
            .order_by(CrmPipelineStage.stage_order.asc())
            .limit(1)
        ).scalar_one_or_none()
    )
    if stage is None or stage.tenant_id != tenant_id:
        raise AppError(code="STAGE_NOT_FOUND", message="Pipeline stage not found.", status_code=404)
    prob = payload.probability if payload.probability is not None else stage.default_probability
    opp_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="crm_opportunity", prefix="OPP"
    )
    opp = CrmOpportunity(
        tenant_id=tenant_id,
        opportunity_number=opp_num,
        title=payload.title.strip(),
        pipeline_id=payload.pipeline_id,
        stage_id=stage.id,
        customer_id=payload.customer_id,
        lead_id=payload.lead_id,
        campaign_id=payload.campaign_id,
        owner_user_id=payload.owner_user_id or actor_user_id,
        value=round_money(payload.value),
        currency=payload.currency,
        probability=prob,
        weighted_value=calculate_weighted_pipeline_value(payload.value, prob),
        expected_close_date=payload.expected_close_date,
        competitor_info=payload.competitor_info,
        notes=payload.notes,
    )
    session.add(opp)
    session.flush()
    session.add(
        CrmOpportunityStageHistory(
            tenant_id=tenant_id,
            opportunity_id=opp.id,
            from_stage_id=None,
            to_stage_id=stage.id,
            changed_by_user_id=actor_user_id,
            reason="Initial stage",
        )
    )
    session.refresh(opp)
    session.commit()
    return opp


def transition_opportunity_stage(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    opportunity_id: uuid.UUID,
    to_stage_id: uuid.UUID,
    reason: str | None = None,
) -> CrmOpportunity:
    opp = session.get(CrmOpportunity, opportunity_id)
    if opp is None or opp.tenant_id != tenant_id:
        raise AppError(code="OPP_NOT_FOUND", message="Opportunity not found.", status_code=404)
    to_stage = session.get(CrmPipelineStage, to_stage_id)
    if (
        to_stage is None
        or to_stage.tenant_id != tenant_id
        or to_stage.pipeline_id != opp.pipeline_id
    ):
        raise AppError(
            code="STAGE_INVALID", message="Target stage invalid for pipeline.", status_code=400
        )
    prev_stage = opp.stage_id
    opp.stage_id = to_stage.id
    opp.probability = to_stage.default_probability
    opp.weighted_value = calculate_weighted_pipeline_value(opp.value, opp.probability)
    if to_stage.is_won:
        opp.status = "won"
        opp.win_reason = reason
        opp.closed_at = datetime.now(tz=UTC)
        if opp.campaign_id:
            session.add(
                CrmCampaignAttribution(
                    tenant_id=tenant_id,
                    campaign_id=opp.campaign_id,
                    opportunity_id=opp.id,
                    attributed_revenue=opp.value,
                )
            )
    elif to_stage.is_lost:
        opp.status = "lost"
        opp.loss_reason = reason
        opp.closed_at = datetime.now(tz=UTC)
    else:
        opp.status = "open"
    session.add(
        CrmOpportunityStageHistory(
            tenant_id=tenant_id,
            opportunity_id=opp.id,
            from_stage_id=prev_stage,
            to_stage_id=to_stage.id,
            changed_by_user_id=actor_user_id,
            reason=reason,
        )
    )
    emit_automation_event(
        session,
        tenant_id=tenant_id,
        trigger_event="opportunity.stage_changed",
        event_data={
            "opportunity_id": str(opp.id),
            "stage_name": to_stage.name,
            "status": opp.status,
            "owner_user_id": str(opp.owner_user_id) if opp.owner_user_id else None,
        },
        idempotency_key=f"opp.stage:{opp.id}:{to_stage.id}",
    )
    session.flush()
    session.refresh(opp)
    session.commit()
    return opp


def create_quotation_for_opportunity(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    opportunity_id: uuid.UUID,
    items: list[SalesLineIn],
    valid_until: date | None = None,
) -> dict[str, Any]:
    """Reuse Phase 5 Quotation engine directly — no duplicate quotation or tax tables."""
    opp = session.get(CrmOpportunity, opportunity_id)
    if opp is None or opp.tenant_id != tenant_id:
        raise AppError(code="OPP_NOT_FOUND", message="Opportunity not found.", status_code=404)
    if opp.customer_id is None:
        raise AppError(
            code="CUSTOMER_REQUIRED",
            message="Link a customer before creating a quotation.",
            status_code=400,
        )
    q = create_quotation(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=QuotationCreate(
            customer_id=opp.customer_id,
            valid_until=valid_until,
            notes=f"Generated from opportunity {opp.opportunity_number}",
            items=items,
        ),
    )
    opp.quotation_id = q.id
    session.flush()
    session.commit()
    return {
        "opportunity_id": str(opp.id),
        "quotation_id": str(q.id),
        "quotation_number": q.quotation_number,
    }


# ---------------------------------------------------------------------------
# Customer 360 View
# ---------------------------------------------------------------------------


def get_customer_360(
    session: Session, tenant_id: uuid.UUID, customer_id: uuid.UUID
) -> dict[str, Any]:
    cust = session.get(Customer, customer_id)
    if cust is None or cust.tenant_id != tenant_id:
        raise AppError(code="CUSTOMER_NOT_FOUND", message="Customer not found.", status_code=404)
    addresses = (
        session.execute(
            select(CustomerAddress).where(
                CustomerAddress.tenant_id == tenant_id,
                CustomerAddress.customer_id == customer_id,
            )
        )
        .scalars()
        .all()
    )
    contacts = (
        session.execute(
            select(CrmCustomerContact).where(
                CrmCustomerContact.tenant_id == tenant_id,
                CrmCustomerContact.customer_id == customer_id,
            )
        )
        .scalars()
        .all()
    )
    tags = session.execute(
        select(CrmCustomerTag.name, CrmCustomerTag.color_hex)
        .join(CrmCustomerTagAssignment, CrmCustomerTagAssignment.tag_id == CrmCustomerTag.id)
        .where(
            CrmCustomerTagAssignment.tenant_id == tenant_id,
            CrmCustomerTagAssignment.customer_id == customer_id,
        )
    ).all()
    opps = (
        session.execute(
            select(CrmOpportunity).where(
                CrmOpportunity.tenant_id == tenant_id,
                CrmOpportunity.customer_id == customer_id,
            )
        )
        .scalars()
        .all()
    )
    quotes = (
        session.execute(
            select(Quotation).where(
                Quotation.tenant_id == tenant_id, Quotation.customer_id == customer_id
            )
        )
        .scalars()
        .all()
    )
    orders = (
        session.execute(
            select(Order).where(Order.tenant_id == tenant_id, Order.customer_id == customer_id)
        )
        .scalars()
        .all()
    )
    invoices = (
        session.execute(
            select(CustomerInvoice).where(
                CustomerInvoice.tenant_id == tenant_id,
                CustomerInvoice.customer_id == customer_id,
            )
        )
        .scalars()
        .all()
    )
    payments = (
        session.execute(
            select(CustomerPayment).where(
                CustomerPayment.tenant_id == tenant_id,
                CustomerPayment.customer_id == customer_id,
            )
        )
        .scalars()
        .all()
    )
    tickets = (
        session.execute(
            select(CrmSupportTicket).where(
                CrmSupportTicket.tenant_id == tenant_id,
                CrmSupportTicket.customer_id == customer_id,
            )
        )
        .scalars()
        .all()
    )
    activities = (
        session.execute(
            select(CrmActivity)
            .where(CrmActivity.tenant_id == tenant_id, CrmActivity.customer_id == customer_id)
            .order_by(CrmActivity.occurred_at.desc())
            .limit(20)
        )
        .scalars()
        .all()
    )
    tasks = (
        session.execute(
            select(CrmTask).where(
                CrmTask.tenant_id == tenant_id, CrmTask.customer_id == customer_id
            )
        )
        .scalars()
        .all()
    )
    meetings = (
        session.execute(
            select(CrmMeeting).where(
                CrmMeeting.tenant_id == tenant_id, CrmMeeting.customer_id == customer_id
            )
        )
        .scalars()
        .all()
    )
    comms = (
        session.execute(
            select(CrmCommunicationLog)
            .where(
                CrmCommunicationLog.tenant_id == tenant_id,
                CrmCommunicationLog.customer_id == customer_id,
            )
            .order_by(CrmCommunicationLog.created_at.desc())
            .limit(20)
        )
        .scalars()
        .all()
    )
    return {
        "customer": {
            "id": str(cust.id),
            "customer_code": cust.customer_code,
            "customer_type": cust.customer_type,
            "full_name": cust.full_name,
            "email": cust.email,
            "phone": cust.phone,
            "status": cust.status,
        },
        "addresses": [
            {"type": a.address_type, "street": a.street_address, "city": a.city} for a in addresses
        ],
        "contacts": [
            {
                "id": str(c.id),
                "full_name": c.full_name,
                "role_title": c.role_title,
                "email": c.email,
            }
            for c in contacts
        ],
        "tags": [{"name": t[0], "color_hex": t[1]} for t in tags],
        "opportunities": [
            {
                "id": str(o.id),
                "number": o.opportunity_number,
                "title": o.title,
                "value": str(o.value),
                "status": o.status,
            }
            for o in opps
        ],
        "quotations": [
            {
                "id": str(q.id),
                "number": q.quotation_number,
                "grand_total": str(q.grand_total),
                "status": q.status,
            }
            for q in quotes
        ],
        "orders": [
            {
                "id": str(o.id),
                "number": o.order_number,
                "grand_total": str(o.grand_total),
                "status": o.status,
            }
            for o in orders
        ],
        "invoices": [
            {
                "id": str(i.id),
                "number": i.invoice_number,
                "grand_total": str(i.grand_total),
                "status": i.status,
            }
            for i in invoices
        ],
        "payments": [
            {"id": str(p.id), "amount": str(p.amount), "payment_date": p.payment_date.isoformat()}
            for p in payments
        ],
        "tickets": [
            {"id": str(t.id), "number": t.ticket_number, "subject": t.subject, "status": t.status}
            for t in tickets
        ],
        "activities": [
            {
                "id": str(a.id),
                "type": a.activity_type,
                "title": a.title,
                "occurred_at": a.occurred_at.isoformat(),
            }
            for a in activities
        ],
        "tasks": [
            {"id": str(t.id), "title": t.title, "status": t.status, "priority": t.priority}
            for t in tasks
        ],
        "meetings": [
            {
                "id": str(m.id),
                "title": m.title,
                "starts_at": m.starts_at.isoformat(),
                "status": m.status,
            }
            for m in meetings
        ],
        "communications": [
            {
                "id": str(c.id),
                "channel": c.channel,
                "direction": c.direction,
                "status": c.delivery_status,
            }
            for c in comms
        ],
    }


# ---------------------------------------------------------------------------
# Activities, Tasks, Meetings & Communication Logs
# ---------------------------------------------------------------------------


def create_activity(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: ActivityCreate,
) -> CrmActivity:
    act = CrmActivity(
        tenant_id=tenant_id,
        activity_type=payload.activity_type,
        title=payload.title.strip(),
        description=payload.description,
        occurred_at=payload.occurred_at or datetime.now(tz=UTC),
        assigned_user_id=actor_user_id,
        lead_id=payload.lead_id,
        customer_id=payload.customer_id,
        opportunity_id=payload.opportunity_id,
        is_completed=payload.is_completed,
    )
    session.add(act)
    session.flush()
    session.refresh(act)
    session.commit()
    return act


def create_task(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: TaskCreate,
) -> CrmTask:
    task = CrmTask(
        tenant_id=tenant_id,
        title=payload.title.strip(),
        description=payload.description,
        due_at=payload.due_at,
        priority=payload.priority,
        recurrence_rule=payload.recurrence_rule,
        assigned_user_id=payload.assigned_user_id or actor_user_id,
        lead_id=payload.lead_id,
        customer_id=payload.customer_id,
        opportunity_id=payload.opportunity_id,
    )
    session.add(task)
    session.flush()
    session.refresh(task)
    session.commit()
    return task


def add_task_comment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    task_id: uuid.UUID,
    body: str,
) -> CrmTaskComment:
    task = session.get(CrmTask, task_id)
    if task is None or task.tenant_id != tenant_id:
        raise AppError(code="TASK_NOT_FOUND", message="Task not found.", status_code=404)
    c = CrmTaskComment(
        tenant_id=tenant_id, task_id=task.id, author_user_id=actor_user_id, body=body.strip()
    )
    session.add(c)
    session.flush()
    session.refresh(c)
    session.commit()
    return c


def create_meeting(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: MeetingCreate,
) -> tuple[CrmMeeting, str]:
    if payload.ends_at <= payload.starts_at:
        raise AppError(
            code="INVALID_MEETING_TIME",
            message="Meeting end time must be after start time.",
            status_code=400,
        )
    mtg = CrmMeeting(
        tenant_id=tenant_id,
        title=payload.title.strip(),
        agenda=payload.agenda,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        timezone=payload.timezone,
        location=payload.location,
        online_url=payload.online_url,
        participants=payload.participants,
        organizer_user_id=actor_user_id,
        lead_id=payload.lead_id,
        customer_id=payload.customer_id,
        opportunity_id=payload.opportunity_id,
    )
    session.add(mtg)
    session.flush()
    sync_res = UnconfiguredCalendarAdapter().sync_event(
        title=mtg.title,
        starts_at_iso=mtg.starts_at.isoformat(),
        ends_at_iso=mtg.ends_at.isoformat(),
    )
    session.refresh(mtg)
    session.commit()
    return mtg, sync_res.status


def create_comm_template(
    session: Session, *, tenant_id: uuid.UUID, payload: CommTemplateCreate
) -> CrmCommunicationTemplate:
    tpl = CrmCommunicationTemplate(
        tenant_id=tenant_id,
        code=payload.code.strip().lower(),
        name=payload.name.strip(),
        channel=payload.channel,
        subject=payload.subject,
        body_html=payload.body_html,
        body_text=payload.body_text,
    )
    session.add(tpl)
    session.flush()
    session.refresh(tpl)
    session.commit()
    return tpl
