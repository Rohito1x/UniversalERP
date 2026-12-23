"""Sub-phase 7J: IT & Consultancy services (projects, timesheets, tickets & GL billing)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.core.sequences import next_document_number
from app.industries.common import post_simple_gl
from app.industries.consultancy.models import ServiceProject, SupportTicket, Timesheet


class ServiceProjectCreate(BaseModel):
    project_code: str = Field(..., min_length=1, max_length=48)
    name: str = Field(..., min_length=1, max_length=180)
    customer_id: uuid.UUID | None = None
    hourly_rate: Decimal = Field(default=Decimal("0"), ge=0)


class TimesheetCreate(BaseModel):
    project_id: uuid.UUID
    work_date: date | None = None
    hours: Decimal = Field(..., gt=0, le=24)
    is_billable: bool = True
    description: str | None = None


class TicketCreate(BaseModel):
    customer_id: uuid.UUID | None = None
    subject: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    sla_hours: int = Field(default=24, ge=1, le=720)


def create_service_project(
    session: Session, *, tenant_id: uuid.UUID, payload: ServiceProjectCreate
) -> ServiceProject:
    p = ServiceProject(
        tenant_id=tenant_id,
        project_code=payload.project_code.strip().upper(),
        name=payload.name.strip(),
        customer_id=payload.customer_id,
        hourly_rate=round_money(payload.hourly_rate),
    )
    session.add(p)
    session.flush()
    session.refresh(p)
    session.commit()
    return p


def list_service_projects(session: Session, tenant_id: uuid.UUID) -> list[ServiceProject]:
    return list(
        session.execute(select(ServiceProject).where(ServiceProject.tenant_id == tenant_id))
        .scalars()
        .all()
    )


def log_timesheet(
    session: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID, payload: TimesheetCreate
) -> Timesheet:
    proj = session.get(ServiceProject, payload.project_id)
    if proj is None or proj.tenant_id != tenant_id:
        raise AppError(
            code="PROJECT_NOT_FOUND", message="Service project not found.", status_code=404
        )
    ts = Timesheet(
        tenant_id=tenant_id,
        project_id=proj.id,
        user_id=user_id,
        work_date=payload.work_date or date.today(),
        hours=payload.hours,
        is_billable=payload.is_billable,
        description=payload.description,
    )
    session.add(ts)
    session.flush()
    session.refresh(ts)
    session.commit()
    return ts


def bill_project_timesheets(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, project_id: uuid.UUID
) -> dict[str, Any]:
    proj = session.execute(
        select(ServiceProject)
        .where(ServiceProject.id == project_id, ServiceProject.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if proj is None:
        raise AppError(
            code="PROJECT_NOT_FOUND", message="Service project not found.", status_code=404
        )
    unbilled = list(
        session.execute(
            select(Timesheet).where(
                Timesheet.tenant_id == tenant_id,
                Timesheet.project_id == proj.id,
                Timesheet.is_billable.is_(True),
                Timesheet.is_billed.is_(False),
            )
        )
        .scalars()
        .all()
    )
    total_hours = sum((t.hours for t in unbilled), ZERO)
    amount = round_money(total_hours * proj.hourly_rate)
    if amount <= ZERO:
        return {"project_id": str(proj.id), "hours_billed": "0", "amount_billed": "0.0000"}
    bnum = next_document_number(session, tenant_id=tenant_id, doc_type="srv_bill", prefix="SRV")
    post_simple_gl(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        entry_date=date.today(),
        reference_number=bnum,
        description=f"Consultancy billing {bnum} ({proj.name}: {total_hours}h)",
        source_module="consultancy",
        source_id=str(proj.id),
        idempotency_key=f"srv-bill:{bnum}",
        debit_code="1100",
        credit_code="4010",
        amount=amount,
        customer_id=proj.customer_id,
    )
    for t in unbilled:
        t.is_billed = True
    session.commit()
    return {
        "project_id": str(proj.id),
        "bill_number": bnum,
        "hours_billed": str(total_hours),
        "amount_billed": str(amount),
    }


def create_ticket(
    session: Session, *, tenant_id: uuid.UUID, payload: TicketCreate
) -> SupportTicket:
    tnum = next_document_number(session, tenant_id=tenant_id, doc_type="ticket", prefix="TKT")
    tk = SupportTicket(
        tenant_id=tenant_id,
        ticket_number=tnum,
        customer_id=payload.customer_id,
        subject=payload.subject.strip(),
        description=payload.description,
        priority=payload.priority,
        sla_hours=payload.sla_hours,
    )
    session.add(tk)
    session.flush()
    session.refresh(tk)
    session.commit()
    return tk


def get_consultancy_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    unbilled_hrs = Decimal(
        str(
            session.execute(
                select(func.coalesce(func.sum(Timesheet.hours), 0)).where(
                    Timesheet.tenant_id == tenant_id,
                    Timesheet.is_billable.is_(True),
                    Timesheet.is_billed.is_(False),
                )
            ).scalar_one()
        )
    )
    return {
        "active_projects": len(list_service_projects(session, tenant_id)),
        "unbilled_hours": str(round_money(unbilled_hrs)),
        "open_tickets": int(
            session.execute(
                select(func.count(SupportTicket.id)).where(
                    SupportTicket.tenant_id == tenant_id, SupportTicket.status == "open"
                )
            ).scalar_one()
        ),
    }
