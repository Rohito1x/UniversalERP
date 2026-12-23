"""Phase 9E customer support tickets, portal, SLA, escalations, knowledge base & feedback."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.sequences import next_document_number
from app.crm.automation_service import emit_automation_event, record_crm_audit
from app.crm.engagement_models import (
    CrmCustomerFeedback,
    CrmEscalationRule,
    CrmKnowledgeArticle,
    CrmSlaEvent,
    CrmSlaPolicy,
    CrmSupportTicket,
    CrmTicketMessage,
)
from app.hr.models import InAppNotification


def calculate_sla_deadline(
    start_at: datetime,
    minutes: int,
    *,
    tz_name: str = "Asia/Kathmandu",
    business_hours_only: bool = True,
    work_start: str = "09:00",
    work_end: str = "18:00",
    weekend_days: set[int] | None = None,
) -> datetime:
    """Compute timezone-aware SLA deadline respecting business hours and weekend days."""
    if minutes <= 0:
        return start_at.astimezone(UTC)
    if not business_hours_only:
        return (start_at + timedelta(minutes=minutes)).astimezone(UTC)

    tz = ZoneInfo(tz_name)
    weekends = weekend_days if weekend_days is not None else {5}  # Nepal Saturday default
    sh, sm = (int(p) for p in work_start.split(":"))
    eh, em = (int(p) for p in work_end.split(":"))
    cur = start_at.astimezone(tz)
    remaining = minutes

    while remaining > 0:
        if cur.weekday() in weekends:
            cur = datetime.combine(cur.date() + timedelta(days=1), time(sh, sm), tzinfo=tz)
            continue
        day_start = datetime.combine(cur.date(), time(sh, sm), tzinfo=tz)
        day_end = datetime.combine(cur.date(), time(eh, em), tzinfo=tz)
        if cur < day_start:
            cur = day_start
        if cur >= day_end:
            cur = datetime.combine(cur.date() + timedelta(days=1), time(sh, sm), tzinfo=tz)
            continue
        avail = int((day_end - cur).total_seconds() // 60)
        if remaining <= avail:
            cur = cur + timedelta(minutes=remaining)
            remaining = 0
        else:
            remaining -= avail
            cur = datetime.combine(cur.date() + timedelta(days=1), time(sh, sm), tzinfo=tz)
    return cur.astimezone(UTC)


class SlaPolicyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    priority: str = Field(default="medium", pattern="^(low|medium|high|urgent)$")
    first_response_minutes: int = Field(default=240, ge=1)
    resolution_minutes: int = Field(default=1440, ge=1)
    business_hours_only: bool = True
    timezone: str = "Asia/Kathmandu"


class TicketCreate(BaseModel):
    customer_id: uuid.UUID
    category_id: uuid.UUID | None = None
    subject: str = Field(..., min_length=3, max_length=240)
    description: str = Field(..., min_length=3)
    priority: str = Field(default="medium", pattern="^(low|medium|high|urgent)$")
    department_id: uuid.UUID | None = None
    assigned_agent_user_id: uuid.UUID | None = None


class TicketReplyCreate(BaseModel):
    body: str = Field(..., min_length=1)
    is_internal: bool = False


class KbArticleCreate(BaseModel):
    category_id: uuid.UUID | None = None
    title: str = Field(..., min_length=3, max_length=220)
    slug: str = Field(..., min_length=3, max_length=120, pattern="^[a-z0-9-]+$")
    content: str = Field(..., min_length=10)
    visibility: str = Field(default="authenticated", pattern="^(public|authenticated)$")


class FeedbackCreate(BaseModel):
    customer_id: uuid.UUID | None = None
    ticket_id: uuid.UUID | None = None
    feedback_type: str = "ticket_csat"
    rating: int = Field(..., ge=1, le=5)
    comment: str | None = None


def create_sla_policy(
    session: Session, *, tenant_id: uuid.UUID, payload: SlaPolicyCreate
) -> CrmSlaPolicy:
    p = CrmSlaPolicy(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        priority=payload.priority,
        first_response_minutes=payload.first_response_minutes,
        resolution_minutes=payload.resolution_minutes,
        business_hours_only=payload.business_hours_only,
        timezone=payload.timezone,
    )
    session.add(p)
    session.flush()
    session.refresh(p)
    session.commit()
    return p


def create_ticket(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    payload: TicketCreate,
) -> CrmSupportTicket:
    policy = session.execute(
        select(CrmSlaPolicy)
        .where(
            CrmSlaPolicy.tenant_id == tenant_id,
            CrmSlaPolicy.priority == payload.priority,
            CrmSlaPolicy.is_active.is_(True),
        )
        .limit(1)
    ).scalar_one_or_none()
    now = datetime.now(tz=UTC)
    fr_due = (
        calculate_sla_deadline(
            now,
            policy.first_response_minutes,
            tz_name=policy.timezone,
            business_hours_only=policy.business_hours_only,
        )
        if policy
        else None
    )
    res_due = (
        calculate_sla_deadline(
            now,
            policy.resolution_minutes,
            tz_name=policy.timezone,
            business_hours_only=policy.business_hours_only,
        )
        if policy
        else None
    )
    tkt_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="crm_ticket", prefix="TKT"
    )
    tkt = CrmSupportTicket(
        tenant_id=tenant_id,
        ticket_number=tkt_num,
        customer_id=payload.customer_id,
        category_id=payload.category_id,
        sla_policy_id=policy.id if policy else None,
        department_id=payload.department_id,
        assigned_agent_user_id=payload.assigned_agent_user_id,
        subject=payload.subject.strip(),
        description=payload.description,
        priority=payload.priority,
        first_response_due_at=fr_due,
        resolution_due_at=res_due,
        created_by_user_id=actor_user_id,
    )
    session.add(tkt)
    session.flush()
    emit_automation_event(
        session,
        tenant_id=tenant_id,
        trigger_event="ticket.created",
        event_data={
            "ticket_id": str(tkt.id),
            "priority": tkt.priority,
            "owner_user_id": str(tkt.assigned_agent_user_id)
            if tkt.assigned_agent_user_id
            else None,
        },
        idempotency_key=f"ticket.created:{tkt.id}",
    )
    session.refresh(tkt)
    session.commit()
    return tkt


def reply_to_ticket(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    ticket_id: uuid.UUID,
    payload: TicketReplyCreate,
    enforce_customer_id: uuid.UUID | None = None,
) -> CrmTicketMessage:
    tkt = session.get(CrmSupportTicket, ticket_id)
    if tkt is None or tkt.tenant_id != tenant_id:
        raise AppError(code="TICKET_NOT_FOUND", message="Ticket not found.", status_code=404)
    if enforce_customer_id is not None and tkt.customer_id != enforce_customer_id:
        raise AppError(
            code="PERMISSION_DENIED",
            message="You cannot access another customer's ticket.",
            status_code=403,
        )
    if enforce_customer_id is not None and payload.is_internal:
        raise AppError(
            code="PERMISSION_DENIED",
            message="Customers cannot post internal notes.",
            status_code=403,
        )
    msg = CrmTicketMessage(
        tenant_id=tenant_id,
        ticket_id=tkt.id,
        author_user_id=actor_user_id,
        is_internal=payload.is_internal,
        body=payload.body.strip(),
    )
    if not payload.is_internal and enforce_customer_id is None and tkt.first_responded_at is None:
        tkt.first_responded_at = datetime.now(tz=UTC)
    session.add(msg)
    session.flush()
    session.refresh(msg)
    session.commit()
    return msg


def run_sla_breach_sweep(session: Session, tenant_id: uuid.UUID) -> int:
    """Detect breached tickets, mark SLA breach, create events & escalation notifications."""
    now = datetime.now(tz=UTC)
    overdue = (
        session.execute(
            select(CrmSupportTicket).where(
                CrmSupportTicket.tenant_id == tenant_id,
                CrmSupportTicket.status.notin_(("resolved", "closed")),
                CrmSupportTicket.sla_breached.is_(False),
                CrmSupportTicket.resolution_due_at.is_not(None),
                CrmSupportTicket.resolution_due_at < now,
            )
        )
        .scalars()
        .all()
    )
    count = 0
    for tkt in overdue:
        tkt.sla_breached = True
        tkt.status = "escalated"
        session.add(
            CrmSlaEvent(
                tenant_id=tenant_id,
                ticket_id=tkt.id,
                event_type="resolution_breached",
                details=(
                    f"Resolution SLA missed ({tkt.resolution_due_at.isoformat()})."
                    if tkt.resolution_due_at is not None
                    else "Resolution SLA missed."
                ),
            )
        )
        if tkt.sla_policy_id:
            esc_rules = (
                session.execute(
                    select(CrmEscalationRule).where(
                        CrmEscalationRule.tenant_id == tenant_id,
                        CrmEscalationRule.sla_policy_id == tkt.sla_policy_id,
                        CrmEscalationRule.is_active.is_(True),
                    )
                )
                .scalars()
                .all()
            )
            for er in esc_rules:
                if er.escalate_to_user_id:
                    session.add(
                        InAppNotification(
                            tenant_id=tenant_id,
                            recipient_user_id=er.escalate_to_user_id,
                            event_type="crm.sla_breached",
                            title=f"SLA Breach: {tkt.ticket_number}",
                            message=er.notify_message,
                        )
                    )
        emit_automation_event(
            session,
            tenant_id=tenant_id,
            trigger_event="ticket.sla_breached",
            event_data={
                "ticket_id": str(tkt.id),
                "priority": tkt.priority,
                "owner_user_id": str(tkt.assigned_agent_user_id)
                if tkt.assigned_agent_user_id
                else None,
            },
            idempotency_key=f"ticket.sla_breached:{tkt.id}",
        )
        count += 1
    session.flush()
    session.commit()
    return count


def create_kb_article(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: KbArticleCreate,
) -> CrmKnowledgeArticle:
    art = CrmKnowledgeArticle(
        tenant_id=tenant_id,
        category_id=payload.category_id,
        title=payload.title.strip(),
        slug=payload.slug.strip().lower(),
        content=payload.content,
        visibility=payload.visibility,
        status="draft",
        author_user_id=actor_user_id,
    )
    session.add(art)
    session.flush()
    session.refresh(art)
    session.commit()
    return art


def publish_kb_article(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    article_id: uuid.UUID,
) -> CrmKnowledgeArticle:
    art = session.get(CrmKnowledgeArticle, article_id)
    if art is None or art.tenant_id != tenant_id:
        raise AppError(code="ARTICLE_NOT_FOUND", message="Article not found.", status_code=404)
    art.status = "published"
    art.approved_by_user_id = actor_user_id
    art.published_at = datetime.now(tz=UTC)
    record_crm_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="kb_article.published",
        resource_type="kb_article",
        resource_id=str(art.id),
    )
    session.flush()
    session.refresh(art)
    session.commit()
    return art


def record_customer_feedback(
    session: Session, *, tenant_id: uuid.UUID, payload: FeedbackCreate
) -> CrmCustomerFeedback:
    fb = CrmCustomerFeedback(
        tenant_id=tenant_id,
        customer_id=payload.customer_id,
        ticket_id=payload.ticket_id,
        feedback_type=payload.feedback_type,
        rating=payload.rating,
        comment=payload.comment,
    )
    session.add(fb)
    session.flush()
    session.refresh(fb)
    session.commit()
    return fb
