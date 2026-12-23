"""Customer-facing Support Portal APIs strictly scoped to the authenticated customer."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.core.exceptions import AppError
from app.crm import support_service as sup_svc
from app.crm.engagement_models import (
    CrmCustomerContact,
    CrmKnowledgeArticle,
    CrmSupportTicket,
    CrmTicketMessage,
)
from app.database.session import get_db

router = APIRouter(prefix="/support-portal", tags=["Customer Support Portal"])


class PortalTicketCreate(BaseModel):
    subject: str = Field(..., min_length=3, max_length=240)
    description: str = Field(..., min_length=3)
    priority: str = Field(default="medium", pattern="^(low|medium|high|urgent)$")


class PortalReplyCreate(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)


def _resolve_portal_customer(
    db: Session, auth: AuthenticatedContext
) -> tuple[uuid.UUID, uuid.UUID]:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="crm",
        permission="support_portal:access",
    )
    contact = db.execute(
        select(CrmCustomerContact).where(
            CrmCustomerContact.tenant_id == tid,
            CrmCustomerContact.portal_user_id == auth.user.id,
        )
    ).scalar_one_or_none()
    if contact is None:
        raise AppError(
            code="PORTAL_ACCESS_UNLINKED",
            message="User is not linked to a customer portal profile.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return tid, contact.customer_id


@router.get("/tickets")
def portal_list_tickets(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, cust_id = _resolve_portal_customer(db, auth)
    rows = (
        db.execute(
            select(CrmSupportTicket)
            .where(
                CrmSupportTicket.tenant_id == tid,
                CrmSupportTicket.customer_id == cust_id,
            )
            .order_by(CrmSupportTicket.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(t.id),
            "ticket_number": t.ticket_number,
            "subject": t.subject,
            "priority": t.priority,
            "status": t.status,
            "created_at": t.created_at.isoformat(),
        }
        for t in rows
    ]


@router.post("/tickets", status_code=status.HTTP_201_CREATED)
def portal_create_ticket(
    payload: PortalTicketCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, cust_id = _resolve_portal_customer(db, auth)
    t = sup_svc.create_ticket(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        payload=sup_svc.TicketCreate(
            customer_id=cust_id,
            subject=payload.subject,
            description=payload.description,
            priority=payload.priority,
        ),
    )
    return {"id": str(t.id), "ticket_number": t.ticket_number, "status": t.status}


@router.get("/tickets/{ticket_id}/messages")
def portal_list_messages(
    ticket_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, cust_id = _resolve_portal_customer(db, auth)
    tkt = db.get(CrmSupportTicket, ticket_id)
    if tkt is None or tkt.tenant_id != tid or tkt.customer_id != cust_id:
        raise AppError(
            code="PERMISSION_DENIED",
            message="You cannot view another customer's ticket.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    msgs = (
        db.execute(
            select(CrmTicketMessage)
            .where(
                CrmTicketMessage.tenant_id == tid,
                CrmTicketMessage.ticket_id == tkt.id,
                CrmTicketMessage.is_internal.is_(False),
            )
            .order_by(CrmTicketMessage.created_at.asc())
        )
        .scalars()
        .all()
    )
    return [{"id": str(m.id), "body": m.body, "created_at": m.created_at.isoformat()} for m in msgs]


@router.post("/tickets/{ticket_id}/reply", status_code=status.HTTP_201_CREATED)
def portal_reply_ticket(
    ticket_id: uuid.UUID,
    payload: PortalReplyCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, cust_id = _resolve_portal_customer(db, auth)
    m = sup_svc.reply_to_ticket(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        ticket_id=ticket_id,
        payload=sup_svc.TicketReplyCreate(body=payload.body, is_internal=False),
        enforce_customer_id=cust_id,
    )
    return {"id": str(m.id), "body": m.body}


@router.get("/kb")
def portal_search_kb(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = Query(default=None, max_length=120),
) -> list[dict[str, str]]:
    tid, _ = _resolve_portal_customer(db, auth)
    q = select(CrmKnowledgeArticle).where(
        CrmKnowledgeArticle.tenant_id == tid,
        CrmKnowledgeArticle.status == "published",
    )
    if search:
        like = f"%{search.strip()}%"
        q = q.where(CrmKnowledgeArticle.title.ilike(like) | CrmKnowledgeArticle.content.ilike(like))
    rows = db.execute(q.order_by(CrmKnowledgeArticle.published_at.desc()).limit(50)).scalars().all()
    return [{"title": a.title, "slug": a.slug, "content": a.content} for a in rows]
