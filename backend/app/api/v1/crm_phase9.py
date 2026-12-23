"""Phase 9 CRM REST APIs: /api/v1/crm/* (authenticated) and /api/v1/crm-public/*."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.auth.rate_limit import enforce_ip_rate_limit
from app.core.erp_deps import authorize_module_and_permission
from app.core.exceptions import AppError
from app.crm import automation_service as auto_svc
from app.crm import engagement_service as eng_svc
from app.crm import marketing_service as mkt_svc
from app.crm import support_service as sup_svc
from app.crm.engagement_models import (
    CrmActivity,
    CrmAutomationRule,
    CrmCommunicationLog,
    CrmEmailList,
    CrmKnowledgeArticle,
    CrmLead,
    CrmLeadCaptureForm,
    CrmLeadScoringRule,
    CrmMeeting,
    CrmOpportunity,
    CrmPipeline,
    CrmPipelineStage,
    CrmSupportTicket,
    CrmTask,
)
from app.database.session import get_db
from app.database.tenant_context import set_tenant_context
from app.reports.service import export_rows_csv
from app.sales.schemas import SalesLineIn

router = APIRouter(prefix="/crm", tags=["CRM, Pipeline, Marketing & Support"])
public_router = APIRouter(prefix="/crm-public", tags=["CRM Public Forms & KB"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> tuple[uuid.UUID, str]:
    return authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="crm",
        permission=perm,
    )


class LeadAssignIn(BaseModel):
    assigned_to_user_id: uuid.UUID
    reason: str | None = None


class LeadConvertIn(BaseModel):
    pipeline_id: uuid.UUID


class OppStageMoveIn(BaseModel):
    to_stage_id: uuid.UUID
    reason: str | None = None


class OppQuoteIn(BaseModel):
    valid_until: date | None = None
    items: list[SalesLineIn] = Field(..., min_length=1)


class TaskCommentIn(BaseModel):
    body: str = Field(..., min_length=1, max_length=2000)


class UnsubscribeIn(BaseModel):
    email: str = Field(..., min_length=5, max_length=320)
    reason: str = "unsubscribe"


# ---------------------------------------------------------------------------
# 9A: Dashboard, Sources, Leads, Capture Forms, Assignment & Scoring
# ---------------------------------------------------------------------------


@router.get("/dashboard")
def crm_dashboard(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    owner_user_id: uuid.UUID | None = Query(default=None),
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:read")
    return eng_svc.get_crm_dashboard(db, tid, owner_user_id=owner_user_id)


@router.get("/lead-sources")
def list_lead_sources(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    rows = eng_svc.ensure_default_sources(db, tid)
    return [
        {"id": str(r.id), "code": r.code, "name": r.name, "channel_type": r.channel_type}
        for r in rows
    ]


@router.get("/leads")
def list_leads(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    q = select(CrmLead).where(CrmLead.tenant_id == tid)
    if status_filter:
        q = q.where(CrmLead.status == status_filter)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(CrmLead.lead_name.ilike(like) | CrmLead.company_name.ilike(like))
    rows = (
        db.execute(
            q.order_by(CrmLead.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(r.id),
            "lead_number": r.lead_number,
            "lead_name": r.lead_name,
            "company_name": r.company_name,
            "email": r.email,
            "phone": r.phone,
            "source_name": r.source_name,
            "estimated_budget": str(r.estimated_budget),
            "priority": r.priority,
            "status": r.status,
            "score": r.score,
            "owner_user_id": str(r.owner_user_id) if r.owner_user_id else None,
            "duplicate_of_lead_id": str(r.duplicate_of_lead_id) if r.duplicate_of_lead_id else None,
        }
        for r in rows
    ]


@router.post("/leads", status_code=status.HTTP_201_CREATED)
def post_lead(
    payload: eng_svc.LeadCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    auto_assign: bool = Query(default=False),
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:write")
    lead, warnings = eng_svc.create_lead(
        db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload, auto_assign=auto_assign
    )
    return {
        "id": str(lead.id),
        "lead_number": lead.lead_number,
        "score": lead.score,
        "status": lead.status,
        "owner_user_id": str(lead.owner_user_id) if lead.owner_user_id else None,
        "duplicate_warnings": warnings,
    }


@router.post("/leads/{lead_id}/assign")
def post_assign_lead(
    lead_id: uuid.UUID,
    payload: LeadAssignIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:assign")
    lead = eng_svc.assign_lead(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        lead_id=lead_id,
        assigned_to_user_id=payload.assigned_to_user_id,
        reason=payload.reason,
    )
    return {"id": str(lead.id), "owner_user_id": str(lead.owner_user_id)}


@router.post("/leads/{lead_id}/convert")
def post_convert_lead(
    lead_id: uuid.UUID,
    payload: LeadConvertIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:write")
    return eng_svc.convert_lead_to_customer_and_opportunity(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        lead_id=lead_id,
        pipeline_id=payload.pipeline_id,
    )


@router.post("/scoring-rules", status_code=status.HTTP_201_CREATED)
def post_scoring_rule(
    payload: eng_svc.ScoringRuleCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:pipeline_manage")
    r = CrmLeadScoringRule(tenant_id=tid, **payload.model_dump())
    db.add(r)
    db.flush()
    db.refresh(r)
    db.commit()
    return {"id": str(r.id), "name": r.name, "points": r.points}


@router.post("/lead-forms", status_code=status.HTTP_201_CREATED)
def post_lead_form(
    payload: eng_svc.LeadFormCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:write")
    form = CrmLeadCaptureForm(tenant_id=tid, **payload.model_dump())
    db.add(form)
    db.flush()
    db.refresh(form)
    db.commit()
    return {
        "id": str(form.id),
        "public_slug": form.public_slug,
        "submit_url": f"/api/v1/crm-public/{tid}/forms/{form.public_slug}/submit",
    }


# ---------------------------------------------------------------------------
# 9B: Pipelines, Opportunities, Quotations & Customer 360
# ---------------------------------------------------------------------------


@router.get("/pipelines")
def list_pipelines(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    pipes = db.execute(select(CrmPipeline).where(CrmPipeline.tenant_id == tid)).scalars().all()
    out: list[dict[str, Any]] = []
    for p in pipes:
        stages = (
            db.execute(
                select(CrmPipelineStage)
                .where(CrmPipelineStage.tenant_id == tid, CrmPipelineStage.pipeline_id == p.id)
                .order_by(CrmPipelineStage.stage_order.asc())
            )
            .scalars()
            .all()
        )
        out.append(
            {
                "id": str(p.id),
                "code": p.code,
                "name": p.name,
                "is_default": p.is_default,
                "stages": [
                    {
                        "id": str(s.id),
                        "name": s.name,
                        "stage_order": s.stage_order,
                        "default_probability": str(s.default_probability),
                        "is_won": s.is_won,
                        "is_lost": s.is_lost,
                    }
                    for s in stages
                ],
            }
        )
    return out


@router.post("/pipelines", status_code=status.HTTP_201_CREATED)
def post_pipeline(
    payload: eng_svc.PipelineCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:pipeline_manage")
    p = eng_svc.create_pipeline_with_defaults(db, tenant_id=tid, payload=payload)
    return {"id": str(p.id), "code": p.code, "name": p.name}


@router.get("/opportunities")
def list_opportunities(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    pipeline_id: uuid.UUID | None = Query(default=None),
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    q = select(CrmOpportunity).where(CrmOpportunity.tenant_id == tid)
    if pipeline_id:
        q = q.where(CrmOpportunity.pipeline_id == pipeline_id)
    rows = db.execute(q.order_by(CrmOpportunity.created_at.desc())).scalars().all()
    return [
        {
            "id": str(o.id),
            "opportunity_number": o.opportunity_number,
            "title": o.title,
            "pipeline_id": str(o.pipeline_id),
            "stage_id": str(o.stage_id),
            "customer_id": str(o.customer_id) if o.customer_id else None,
            "quotation_id": str(o.quotation_id) if o.quotation_id else None,
            "value": str(o.value),
            "probability": str(o.probability),
            "weighted_value": str(o.weighted_value),
            "status": o.status,
        }
        for o in rows
    ]


@router.post("/opportunities", status_code=status.HTTP_201_CREATED)
def post_opportunity(
    payload: eng_svc.OpportunityCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:write")
    o = eng_svc.create_opportunity(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {
        "id": str(o.id),
        "opportunity_number": o.opportunity_number,
        "weighted_value": str(o.weighted_value),
    }


@router.post("/opportunities/{opportunity_id}/stage")
def post_move_stage(
    opportunity_id: uuid.UUID,
    payload: OppStageMoveIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:write")
    o = eng_svc.transition_opportunity_stage(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        opportunity_id=opportunity_id,
        to_stage_id=payload.to_stage_id,
        reason=payload.reason,
    )
    return {
        "id": str(o.id),
        "stage_id": str(o.stage_id),
        "status": o.status,
        "weighted_value": str(o.weighted_value),
    }


@router.post("/opportunities/{opportunity_id}/quotation", status_code=status.HTTP_201_CREATED)
def post_opportunity_quotation(
    opportunity_id: uuid.UUID,
    payload: OppQuoteIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:write")
    return eng_svc.create_quotation_for_opportunity(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        opportunity_id=opportunity_id,
        items=payload.items,
        valid_until=payload.valid_until,
    )


@router.get("/customers/{customer_id}/360")
def customer_360(
    customer_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:read")
    return eng_svc.get_customer_360(db, tid, customer_id)


# ---------------------------------------------------------------------------
# 9C: Activities, Tasks, Meetings & Communications
# ---------------------------------------------------------------------------


@router.get("/activities")
def list_activities(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    rows = (
        db.execute(
            select(CrmActivity)
            .where(CrmActivity.tenant_id == tid)
            .order_by(CrmActivity.occurred_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(a.id),
            "activity_type": a.activity_type,
            "title": a.title,
            "occurred_at": a.occurred_at.isoformat(),
        }
        for a in rows
    ]


@router.post("/activities", status_code=status.HTTP_201_CREATED)
def post_activity(
    payload: eng_svc.ActivityCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:write")
    a = eng_svc.create_activity(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(a.id), "title": a.title}


@router.get("/tasks")
def list_tasks(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    rows = (
        db.execute(
            select(CrmTask).where(CrmTask.tenant_id == tid).order_by(CrmTask.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(t.id),
            "title": t.title,
            "priority": t.priority,
            "status": t.status,
            "due_at": t.due_at.isoformat() if t.due_at else None,
        }
        for t in rows
    ]


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
def post_task(
    payload: eng_svc.TaskCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:write")
    t = eng_svc.create_task(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(t.id), "title": t.title, "status": t.status}


@router.post("/tasks/{task_id}/comments", status_code=status.HTTP_201_CREATED)
def post_task_comment(
    task_id: uuid.UUID,
    payload: TaskCommentIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:write")
    c = eng_svc.add_task_comment(
        db, tenant_id=tid, actor_user_id=auth.user.id, task_id=task_id, body=payload.body
    )
    return {"id": str(c.id), "body": c.body}


@router.get("/meetings")
def list_meetings(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    rows = (
        db.execute(
            select(CrmMeeting)
            .where(CrmMeeting.tenant_id == tid)
            .order_by(CrmMeeting.starts_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(m.id),
            "title": m.title,
            "starts_at": m.starts_at.isoformat(),
            "ends_at": m.ends_at.isoformat(),
            "status": m.status,
        }
        for m in rows
    ]


@router.post("/meetings", status_code=status.HTTP_201_CREATED)
def post_meeting(
    payload: eng_svc.MeetingCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:write")
    m, sync_status = eng_svc.create_meeting(
        db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload
    )
    return {"id": str(m.id), "title": m.title, "calendar_sync_status": sync_status}


@router.post("/communication-templates", status_code=status.HTTP_201_CREATED)
def post_comm_template(
    payload: eng_svc.CommTemplateCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:marketing")
    tpl = eng_svc.create_comm_template(db, tenant_id=tid, payload=payload)
    return {"id": str(tpl.id), "code": tpl.code}


@router.get("/communications")
def list_communications(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    rows = (
        db.execute(
            select(CrmCommunicationLog)
            .where(CrmCommunicationLog.tenant_id == tid)
            .order_by(CrmCommunicationLog.created_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(c.id),
            "channel": c.channel,
            "recipient": c.recipient,
            "delivery_status": c.delivery_status,
            "subject": c.subject,
        }
        for c in rows
    ]


# ---------------------------------------------------------------------------
# 9D: Marketing Campaigns & Email Marketing
# ---------------------------------------------------------------------------


@router.get("/campaigns")
def list_campaigns(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    return mkt_svc.get_campaign_performance(db, tid)


@router.post("/campaigns", status_code=status.HTTP_201_CREATED)
def post_campaign(
    payload: mkt_svc.CampaignCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:marketing")
    c = mkt_svc.create_campaign(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(c.id), "name": c.name, "status": c.status}


@router.get("/email-lists")
def list_email_lists(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    rows = db.execute(select(CrmEmailList).where(CrmEmailList.tenant_id == tid)).scalars().all()
    return [{"id": str(r.id), "name": r.name} for r in rows]


@router.post("/email-lists", status_code=status.HTTP_201_CREATED)
def post_email_list(
    payload: mkt_svc.EmailListCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:marketing")
    lst = mkt_svc.create_email_list(db, tenant_id=tid, payload=payload)
    return {"id": str(lst.id), "name": lst.name}


@router.post("/email-lists/subscribe", status_code=status.HTTP_201_CREATED)
def post_subscribe(
    payload: mkt_svc.EmailSubscribeRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:marketing")
    sub, _tok = mkt_svc.subscribe_email(db, tenant_id=tid, payload=payload)
    return {"id": str(sub.id), "email": sub.email, "status": sub.status}


@router.post("/email-lists/unsubscribe")
def post_unsubscribe(
    payload: UnsubscribeIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    tid, _ = _auth(db, auth, "crm:marketing")
    return mkt_svc.unsubscribe_email(db, tenant_id=tid, email=payload.email, reason=payload.reason)


@router.post("/email-campaigns/send", status_code=status.HTTP_201_CREATED)
def post_send_email_campaign(
    payload: mkt_svc.EmailCampaignCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:campaigns_send")
    ec = mkt_svc.send_email_campaign(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {
        "id": str(ec.id),
        "status": ec.status,
        "sent_count": ec.sent_count,
        "suppressed_count": ec.suppressed_count,
    }


# ---------------------------------------------------------------------------
# 9E: Support Tickets, SLA, Knowledge Base & Feedback
# ---------------------------------------------------------------------------


@router.post("/sla-policies", status_code=status.HTTP_201_CREATED)
def post_sla_policy(
    payload: sup_svc.SlaPolicyCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:support_manage")
    p = sup_svc.create_sla_policy(db, tenant_id=tid, payload=payload)
    return {"id": str(p.id), "name": p.name, "priority": p.priority}


@router.post("/sla/sweep")
def post_sla_sweep(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, int]:
    tid, _ = _auth(db, auth, "crm:support_manage")
    return {"breached_count": sup_svc.run_sla_breach_sweep(db, tid)}


@router.get("/tickets")
def list_tickets(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:support_read")
    rows = (
        db.execute(
            select(CrmSupportTicket)
            .where(CrmSupportTicket.tenant_id == tid)
            .order_by(CrmSupportTicket.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(t.id),
            "ticket_number": t.ticket_number,
            "customer_id": str(t.customer_id),
            "subject": t.subject,
            "priority": t.priority,
            "status": t.status,
            "sla_breached": t.sla_breached,
            "resolution_due_at": t.resolution_due_at.isoformat() if t.resolution_due_at else None,
        }
        for t in rows
    ]


@router.post("/tickets", status_code=status.HTTP_201_CREATED)
def post_ticket(
    payload: sup_svc.TicketCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:support_write")
    t = sup_svc.create_ticket(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(t.id), "ticket_number": t.ticket_number, "status": t.status}


@router.post("/tickets/{ticket_id}/reply", status_code=status.HTTP_201_CREATED)
def post_ticket_reply(
    ticket_id: uuid.UUID,
    payload: sup_svc.TicketReplyCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:support_write")
    m = sup_svc.reply_to_ticket(
        db, tenant_id=tid, actor_user_id=auth.user.id, ticket_id=ticket_id, payload=payload
    )
    return {"id": str(m.id), "is_internal": m.is_internal}


@router.get("/kb/articles")
def list_kb_articles(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:support_read")
    rows = (
        db.execute(select(CrmKnowledgeArticle).where(CrmKnowledgeArticle.tenant_id == tid))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(a.id),
            "title": a.title,
            "slug": a.slug,
            "visibility": a.visibility,
            "status": a.status,
        }
        for a in rows
    ]


@router.post("/kb/articles", status_code=status.HTTP_201_CREATED)
def post_kb_article(
    payload: sup_svc.KbArticleCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:kb_manage")
    a = sup_svc.create_kb_article(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(a.id), "slug": a.slug, "status": a.status}


@router.post("/kb/articles/{article_id}/publish")
def post_publish_kb_article(
    article_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:kb_manage")
    a = sup_svc.publish_kb_article(
        db, tenant_id=tid, actor_user_id=auth.user.id, article_id=article_id
    )
    return {"id": str(a.id), "status": a.status}


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def post_feedback(
    payload: sup_svc.FeedbackCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:support_write")
    fb = sup_svc.record_customer_feedback(db, tenant_id=tid, payload=payload)
    return {"id": str(fb.id), "rating": fb.rating}


# ---------------------------------------------------------------------------
# 9F: Automation Engine & Reports
# ---------------------------------------------------------------------------


@router.get("/automation/rules")
def list_automation_rules(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "crm:read")
    rows = (
        db.execute(select(CrmAutomationRule).where(CrmAutomationRule.tenant_id == tid))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(r.id),
            "name": r.name,
            "trigger_event": r.trigger_event,
            "action_type": r.action_type,
            "is_enabled": r.is_enabled,
        }
        for r in rows
    ]


@router.post("/automation/rules", status_code=status.HTTP_201_CREATED)
def post_automation_rule(
    payload: auto_svc.AutomationRuleCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:automation_manage")
    r = auto_svc.create_automation_rule(
        db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload
    )
    return {"id": str(r.id), "name": r.name}


@router.get("/reports/summary")
def crm_reports_summary(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "crm:reports")
    return auto_svc.build_crm_reports(db, tid)


@router.get("/reports/leads-export")
def export_leads_csv(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid, _ = _auth(db, auth, "crm:reports_export")
    rows = (
        db.execute(
            select(CrmLead).where(CrmLead.tenant_id == tid).order_by(CrmLead.created_at.desc())
        )
        .scalars()
        .all()
    )
    csv_data = export_rows_csv(
        [
            "lead_number",
            "lead_name",
            "company_name",
            "email",
            "phone",
            "source_name",
            "status",
            "score",
            "estimated_budget",
        ],
        [
            [
                r.lead_number,
                r.lead_name,
                r.company_name or "",
                r.email or "",
                r.phone or "",
                r.source_name or "",
                r.status,
                str(r.score),
                str(r.estimated_budget),
            ]
            for r in rows
        ],
    )
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="crm_leads.csv"'},
    )


# ---------------------------------------------------------------------------
# Strictly Isolated Public Endpoints (rate-limited, zero private CRM leakage)
# ---------------------------------------------------------------------------


@public_router.post("/{tenant_id}/forms/{slug}/submit", status_code=status.HTTP_201_CREATED)
def public_submit_lead_form(
    tenant_id: uuid.UUID,
    slug: str,
    payload: eng_svc.PublicLeadSubmission,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    ip = request.client.host if request.client else "unknown"
    enforce_ip_rate_limit("crm_lead_form", ip, max_attempts=20, window_seconds=60)
    set_tenant_context(db, tenant_id)
    form = db.execute(
        select(CrmLeadCaptureForm).where(
            CrmLeadCaptureForm.tenant_id == tenant_id,
            CrmLeadCaptureForm.public_slug == slug,
            CrmLeadCaptureForm.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if form is None:
        raise AppError(code="FORM_NOT_FOUND", message="Enquiry form not found.", status_code=404)
    return eng_svc.submit_public_lead_form(db, form=form, payload=payload, source_ip=ip)


@public_router.get("/{tenant_id}/kb")
def public_list_kb_articles(
    tenant_id: uuid.UUID,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    search: str | None = Query(default=None, max_length=120),
) -> list[dict[str, str]]:
    ip = request.client.host if request.client else "unknown"
    enforce_ip_rate_limit("crm_public_kb", ip, max_attempts=60, window_seconds=60)
    set_tenant_context(db, tenant_id)
    q = select(CrmKnowledgeArticle).where(
        CrmKnowledgeArticle.tenant_id == tenant_id,
        CrmKnowledgeArticle.status == "published",
        CrmKnowledgeArticle.visibility == "public",
    )
    if search:
        like = f"%{search.strip()}%"
        q = q.where(CrmKnowledgeArticle.title.ilike(like) | CrmKnowledgeArticle.content.ilike(like))
    rows = db.execute(q.order_by(CrmKnowledgeArticle.published_at.desc()).limit(50)).scalars().all()
    return [{"title": a.title, "slug": a.slug, "content": a.content} for a in rows]
