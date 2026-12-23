"""Sub-phase 7F: Construction project management, budgets, site expenses & GL posting."""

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
from app.industries.common import post_simple_gl
from app.industries.construction.models import (
    ConstructionProject,
    ProjectExpense,
    ProjectSite,
)


class ProjectCreate(BaseModel):
    project_code: str = Field(..., min_length=1, max_length=48)
    name: str = Field(..., min_length=1, max_length=180)
    customer_id: uuid.UUID | None = None
    location: str | None = None
    budget_amount: Decimal = Field(default=Decimal("0"), ge=0)
    start_date: date | None = None
    end_date: date | None = None


class SiteCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=140)
    site_manager: str | None = None
    location: str | None = None


class ProjectExpenseCreate(BaseModel):
    site_id: uuid.UUID | None = None
    description: str = Field(..., min_length=1, max_length=300)
    amount: Decimal = Field(..., gt=0)
    expense_date: date | None = None
    payment_method: str = Field(default="cash", max_length=40)


def create_project(
    session: Session, *, tenant_id: uuid.UUID, payload: ProjectCreate
) -> ConstructionProject:
    code = payload.project_code.strip().upper()
    dup = session.execute(
        select(ConstructionProject.id).where(
            ConstructionProject.tenant_id == tenant_id, ConstructionProject.project_code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="PROJECT_EXISTS", message="Project code exists.", status_code=409)
    proj = ConstructionProject(
        tenant_id=tenant_id,
        project_code=code,
        name=payload.name.strip(),
        customer_id=payload.customer_id,
        location=payload.location,
        budget_amount=round_money(payload.budget_amount),
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    session.add(proj)
    session.flush()
    session.refresh(proj)
    session.commit()
    return proj


def list_projects(session: Session, tenant_id: uuid.UUID) -> list[ConstructionProject]:
    return list(
        session.execute(
            select(ConstructionProject)
            .where(ConstructionProject.tenant_id == tenant_id)
            .order_by(ConstructionProject.created_at.desc())
        )
        .scalars()
        .all()
    )


def create_site(
    session: Session, *, tenant_id: uuid.UUID, project_id: uuid.UUID, payload: SiteCreate
) -> ProjectSite:
    proj = session.get(ConstructionProject, project_id)
    if proj is None or proj.tenant_id != tenant_id:
        raise AppError(code="PROJECT_NOT_FOUND", message="Project not found.", status_code=404)
    site = ProjectSite(
        tenant_id=tenant_id,
        project_id=proj.id,
        name=payload.name.strip(),
        site_manager=payload.site_manager,
        location=payload.location,
    )
    session.add(site)
    session.flush()
    session.refresh(site)
    session.commit()
    return site


def record_project_expense(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: ProjectExpenseCreate,
) -> ProjectExpense:
    proj = session.execute(
        select(ConstructionProject)
        .where(ConstructionProject.id == project_id, ConstructionProject.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if proj is None:
        raise AppError(code="PROJECT_NOT_FOUND", message="Project not found.", status_code=404)
    amt = round_money(payload.amount)
    edate = payload.expense_date or date.today()
    exp = ProjectExpense(
        tenant_id=tenant_id,
        project_id=proj.id,
        site_id=payload.site_id,
        description=payload.description.strip(),
        amount=amt,
        expense_date=edate,
    )
    session.add(exp)
    session.flush()
    cr_code = "1010" if payload.payment_method in ("bank_transfer", "card", "cheque") else "1000"
    exp.journal_entry_id = post_simple_gl(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        entry_date=edate,
        reference_number=proj.project_code,
        description=f"Site expense ({proj.project_code}): {exp.description}",
        source_module="construction",
        source_id=str(exp.id),
        idempotency_key=f"const-exp:{exp.id}",
        debit_code="5700",
        credit_code=cr_code,
        amount=amt,
    )
    proj.actual_cost = round_money(proj.actual_cost + amt)
    session.flush()
    session.refresh(exp)
    session.commit()
    return exp


def get_construction_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    projs = list_projects(session, tenant_id)
    total_budget = round_money(sum((p.budget_amount for p in projs), ZERO))
    total_actual = round_money(sum((p.actual_cost for p in projs), ZERO))
    return {
        "total_projects": len(projs),
        "total_budget": str(total_budget),
        "total_actual_cost": str(total_actual),
        "budget_variance": str(round_money(total_budget - total_actual)),
        "sites_count": int(
            session.execute(
                select(func.count(ProjectSite.id)).where(ProjectSite.tenant_id == tenant_id)
            ).scalar_one()
        ),
    }
