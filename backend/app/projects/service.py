"""Phase 10A/B/C/F project management, DAG dependencies, time, budgets & recurring services."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.core.sequences import next_document_number
from app.hr.models import InAppNotification
from app.projects.models import (
    PmActivityLog,
    PmAuditLog,
    PmProject,
    PmProjectCostRecord,
    PmProjectMember,
    PmProjectMilestone,
    PmProjectTask,
    PmRecurringTaskRule,
    PmResourceAllocation,
    PmTaskChecklist,
    PmTaskComment,
    PmTaskDependency,
    PmTimeEntry,
    PmTimesheet,
    PmTimesheetApproval,
)

# ---------------------------------------------------------------------------
# Pure Helpers (unit-testable)
# ---------------------------------------------------------------------------


def would_create_dependency_cycle(
    edges: list[tuple[uuid.UUID, uuid.UUID]],
    predecessor_id: uuid.UUID,
    successor_id: uuid.UUID,
) -> bool:
    """Return True if adding edge (predecessor -> successor) creates a cycle (DFS)."""
    if predecessor_id == successor_id:
        return True
    adj: dict[uuid.UUID, list[uuid.UUID]] = {}
    for src, dst in edges:
        adj.setdefault(src, []).append(dst)
    # If predecessor is reachable from successor, adding predecessor->successor closes a cycle.
    stack = [successor_id]
    visited: set[uuid.UUID] = set()
    while stack:
        node = stack.pop()
        if node == predecessor_id:
            return True
        if node in visited:
            continue
        visited.add(node)
        stack.extend(adj.get(node, ()))
    return False


def compute_project_progress(tasks: list[PmProjectTask]) -> Decimal:
    """Compute verified project completion % from underlying non-cancelled tasks."""
    active = [t for t in tasks if t.status != "cancelled"]
    if not active:
        return Decimal("0.00")
    total = sum(
        (Decimal("100") if t.status == "completed" else Decimal(str(t.completion_percent)))
        for t in active
    )
    return (total / Decimal(len(active))).quantize(Decimal("0.01"))


def compute_budget_summary(allocated: Decimal, spent: Decimal) -> dict[str, str]:
    alloc = round_money(allocated)
    sp = round_money(spent)
    variance = round_money(alloc - sp)
    util = round_money((sp * Decimal("100")) / alloc) if alloc > ZERO else ZERO
    return {
        "allocated": str(alloc),
        "spent": str(sp),
        "variance": str(variance),
        "utilization_percent": str(util),
    }


def detect_resource_overallocation(existing_percents: list[Decimal], new_percent: Decimal) -> bool:
    return (sum(existing_percents, ZERO) + new_percent) > Decimal("100.00")


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    description: str | None = None
    category: str | None = None
    project_type: str = Field(default="internal", pattern="^(internal|customer)$")
    customer_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    manager_user_id: uuid.UUID | None = None
    start_date: date | None = None
    expected_end_date: date | None = None
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    is_private: bool = False
    budget_total: Decimal = Field(default=Decimal("0"), ge=0)
    currency: str = "NPR"


class MemberAdd(BaseModel):
    user_id: uuid.UUID
    employee_id: uuid.UUID | None = None
    role_name: str = "member"
    allocation_percent: Decimal = Field(default=Decimal("100"), gt=0, le=100)


class MilestoneCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    description: str | None = None
    target_date: date
    owner_user_id: uuid.UUID | None = None


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=220)
    description: str | None = None
    milestone_id: uuid.UUID | None = None
    parent_task_id: uuid.UUID | None = None
    assignee_user_id: uuid.UUID | None = None
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    start_date: date | None = None
    due_date: date | None = None
    estimated_hours: Decimal = Field(default=Decimal("0"), ge=0)


class DependencyCreate(BaseModel):
    predecessor_task_id: uuid.UUID
    successor_task_id: uuid.UUID
    dependency_type: str = Field(default="FS", pattern="^(FS|SS|FF|SF)$")


class ManualTimeCreate(BaseModel):
    project_id: uuid.UUID
    task_id: uuid.UUID | None = None
    started_at: datetime
    ended_at: datetime
    is_billable: bool = True
    hourly_rate: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = None


class CostCreate(BaseModel):
    cost_type: str = Field(default="other", max_length=32)
    description: str = Field(..., min_length=2, max_length=240)
    amount: Decimal = Field(..., gt=0)
    expense_id: uuid.UUID | None = None
    idempotency_key: str | None = None
    incurred_date: date | None = None


class RecurringRuleCreate(BaseModel):
    project_id: uuid.UUID
    title: str = Field(..., min_length=2, max_length=220)
    assignee_user_id: uuid.UUID | None = None
    frequency: str = Field(default="weekly", pattern="^(daily|weekly|monthly|custom)$")
    interval_days: int = Field(default=7, ge=1, le=365)
    end_date: date | None = None


def _log_activity(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    event_type: str,
    summary: str,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        PmActivityLog(
            tenant_id=tenant_id,
            project_id=project_id,
            actor_user_id=actor_user_id,
            event_type=event_type,
            summary=summary[:280],
            details=details or {},
        )
    )


def _assert_project_access(
    session: Session,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
) -> PmProject:
    proj = session.get(PmProject, project_id)
    if proj is None or proj.tenant_id != tenant_id:
        raise AppError(code="PROJECT_NOT_FOUND", message="Project not found.", status_code=404)
    if proj.is_private and role not in ("owner", "admin"):
        is_member = (
            proj.manager_user_id == user_id
            or proj.created_by == user_id
            or session.execute(
                select(PmProjectMember.id).where(
                    PmProjectMember.tenant_id == tenant_id,
                    PmProjectMember.project_id == project_id,
                    PmProjectMember.user_id == user_id,
                    PmProjectMember.is_active.is_(True),
                )
            ).first()
            is not None
        )
        if not is_member:
            raise AppError(
                code="PRIVATE_PROJECT_DENIED",
                message="You are not authorized to access this private project.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
    return proj


# ---------------------------------------------------------------------------
# Dashboard & Projects
# ---------------------------------------------------------------------------


def get_pm_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    today = date.today()
    proj_counts = {
        r[0]: int(r[1])
        for r in session.execute(
            select(PmProject.status, func.count(PmProject.id))
            .where(PmProject.tenant_id == tenant_id)
            .group_by(PmProject.status)
        ).all()
    }
    total_projects = sum(proj_counts.values())
    delayed = (
        session.scalar(
            select(func.count(PmProject.id)).where(
                PmProject.tenant_id == tenant_id,
                PmProject.status.in_(("planning", "not_started", "active", "on_hold")),
                PmProject.expected_end_date.is_not(None),
                PmProject.expected_end_date < today,
            )
        )
        or 0
    )
    pending_tasks = (
        session.scalar(
            select(func.count(PmProjectTask.id)).where(
                PmProjectTask.tenant_id == tenant_id,
                PmProjectTask.status.notin_(("completed", "cancelled")),
            )
        )
        or 0
    )
    overdue_tasks = (
        session.scalar(
            select(func.count(PmProjectTask.id)).where(
                PmProjectTask.tenant_id == tenant_id,
                PmProjectTask.status.notin_(("completed", "cancelled")),
                PmProjectTask.due_date.is_not(None),
                PmProjectTask.due_date < today,
            )
        )
        or 0
    )
    budget_total = session.scalar(
        select(func.coalesce(func.sum(PmProject.budget_total), 0)).where(
            PmProject.tenant_id == tenant_id
        )
    )
    actual_cost = session.scalar(
        select(func.coalesce(func.sum(PmProjectCostRecord.amount), 0)).where(
            PmProjectCostRecord.tenant_id == tenant_id
        )
    )
    return {
        "total_projects": total_projects,
        "active_projects": proj_counts.get("active", 0),
        "completed_projects": proj_counts.get("completed", 0),
        "delayed_projects": int(delayed),
        "pending_tasks": int(pending_tasks),
        "overdue_tasks": int(overdue_tasks),
        **compute_budget_summary(Decimal(str(budget_total or 0)), Decimal(str(actual_cost or 0))),
    }


def create_project(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: ProjectCreate,
) -> PmProject:
    code = next_document_number(session, tenant_id=tenant_id, doc_type="pm_project", prefix="PRJ")
    proj = PmProject(
        tenant_id=tenant_id,
        project_code=code,
        name=payload.name.strip(),
        description=payload.description,
        category=payload.category,
        project_type=payload.project_type,
        customer_id=payload.customer_id,
        department_id=payload.department_id,
        manager_user_id=payload.manager_user_id or actor_user_id,
        start_date=payload.start_date,
        expected_end_date=payload.expected_end_date,
        priority=payload.priority,
        is_private=payload.is_private,
        budget_total=round_money(payload.budget_total),
        currency=payload.currency,
        created_by=actor_user_id,
    )
    session.add(proj)
    session.flush()
    session.add(
        PmProjectMember(
            tenant_id=tenant_id,
            project_id=proj.id,
            user_id=proj.manager_user_id or actor_user_id,
            role_name="manager",
        )
    )
    _log_activity(
        session, tenant_id, proj.id, actor_user_id, "project.created", f"Created {proj.name}"
    )
    session.add(
        PmAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="project.created",
            resource_type="pm_project",
            resource_id=str(proj.id),
        )
    )
    session.refresh(proj)
    session.commit()
    return proj


def add_project_member(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: MemberAdd,
) -> PmProjectMember:
    m = PmProjectMember(
        tenant_id=tenant_id,
        project_id=project_id,
        user_id=payload.user_id,
        employee_id=payload.employee_id,
        role_name=payload.role_name,
        allocation_percent=payload.allocation_percent,
    )
    session.add(m)
    session.add(
        InAppNotification(
            tenant_id=tenant_id,
            recipient_user_id=payload.user_id,
            event_type="pm.project_assigned",
            title="Added to project",
            message=f"You were assigned role '{payload.role_name}' on a project.",
        )
    )
    _log_activity(
        session, tenant_id, project_id, actor_user_id, "member.added", "Added team member"
    )
    session.flush()
    session.refresh(m)
    session.commit()
    return m


# ---------------------------------------------------------------------------
# Milestones, Tasks & Cycle-Safe Dependencies
# ---------------------------------------------------------------------------


def create_milestone(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: MilestoneCreate,
) -> PmProjectMilestone:
    ms = PmProjectMilestone(
        tenant_id=tenant_id,
        project_id=project_id,
        title=payload.title.strip(),
        description=payload.description,
        target_date=payload.target_date,
        owner_user_id=payload.owner_user_id,
    )
    session.add(ms)
    _log_activity(session, tenant_id, project_id, actor_user_id, "milestone.created", ms.title)
    session.flush()
    session.refresh(ms)
    session.commit()
    return ms


def create_task(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: TaskCreate,
) -> PmProjectTask:
    tcode = next_document_number(session, tenant_id=tenant_id, doc_type="pm_task", prefix="TSK")
    t = PmProjectTask(
        tenant_id=tenant_id,
        project_id=project_id,
        milestone_id=payload.milestone_id,
        parent_task_id=payload.parent_task_id,
        task_code=tcode,
        title=payload.title.strip(),
        description=payload.description,
        assignee_user_id=payload.assignee_user_id,
        priority=payload.priority,
        start_date=payload.start_date,
        due_date=payload.due_date,
        estimated_hours=payload.estimated_hours,
        created_by=actor_user_id,
    )
    session.add(t)
    session.flush()
    _recompute_project_progress(session, tenant_id, project_id)
    if payload.assignee_user_id:
        session.add(
            InAppNotification(
                tenant_id=tenant_id,
                recipient_user_id=payload.assignee_user_id,
                event_type="pm.task_assigned",
                title=f"New task: {tcode}",
                message=f"You were assigned task '{t.title}'.",
            )
        )
    _log_activity(
        session, tenant_id, project_id, actor_user_id, "task.created", f"{tcode}: {t.title}"
    )
    session.refresh(t)
    session.commit()
    return t


def _recompute_project_progress(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> None:
    proj = session.get(PmProject, project_id)
    if proj is None or proj.tenant_id != tenant_id:
        return
    tasks = (
        session.execute(
            select(PmProjectTask).where(
                PmProjectTask.tenant_id == tenant_id,
                PmProjectTask.project_id == project_id,
            )
        )
        .scalars()
        .all()
    )
    proj.progress_percent = compute_project_progress(list(tasks))


def update_task_status(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    task_id: uuid.UUID,
    new_status: str,
    completion_percent: Decimal | None = None,
) -> PmProjectTask:
    t = session.get(PmProjectTask, task_id)
    if t is None or t.tenant_id != tenant_id:
        raise AppError(code="TASK_NOT_FOUND", message="Task not found.", status_code=404)
    t.status = new_status
    if new_status == "completed":
        t.completion_percent = Decimal("100.00")
    elif completion_percent is not None:
        t.completion_percent = completion_percent
    _recompute_project_progress(session, tenant_id, t.project_id)
    _log_activity(
        session,
        tenant_id,
        t.project_id,
        actor_user_id,
        "task.status_changed",
        f"{t.task_code} -> {new_status}",
    )
    session.flush()
    session.refresh(t)
    session.commit()
    return t


def add_task_dependency(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: DependencyCreate,
) -> PmTaskDependency:
    existing_edges = [
        (d.predecessor_task_id, d.successor_task_id)
        for d in session.execute(
            select(PmTaskDependency).where(
                PmTaskDependency.tenant_id == tenant_id,
                PmTaskDependency.project_id == project_id,
            )
        )
        .scalars()
        .all()
    ]
    if would_create_dependency_cycle(
        existing_edges, payload.predecessor_task_id, payload.successor_task_id
    ):
        raise AppError(
            code="CIRCULAR_DEPENDENCY",
            message="Adding this dependency creates a circular task dependency.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    dep = PmTaskDependency(
        tenant_id=tenant_id,
        project_id=project_id,
        predecessor_task_id=payload.predecessor_task_id,
        successor_task_id=payload.successor_task_id,
        dependency_type=payload.dependency_type,
    )
    session.add(dep)
    session.flush()
    session.refresh(dep)
    session.commit()
    return dep


def add_task_comment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    task_id: uuid.UUID,
    body: str,
    mentions: list[str] | None = None,
) -> PmTaskComment:
    t = session.get(PmProjectTask, task_id)
    if t is None or t.tenant_id != tenant_id:
        raise AppError(code="TASK_NOT_FOUND", message="Task not found.", status_code=404)
    c = PmTaskComment(
        tenant_id=tenant_id,
        task_id=t.id,
        author_user_id=actor_user_id,
        body=body.strip(),
        mentions=mentions or [],
    )
    session.add(c)
    session.flush()
    session.refresh(c)
    session.commit()
    return c


def add_checklist_item(
    session: Session, *, tenant_id: uuid.UUID, task_id: uuid.UUID, title: str
) -> PmTaskChecklist:
    item = PmTaskChecklist(tenant_id=tenant_id, task_id=task_id, title=title.strip())
    session.add(item)
    session.flush()
    session.refresh(item)
    session.commit()
    return item


# ---------------------------------------------------------------------------
# Time Tracking, Timesheets, Resource Planning & Budgets
# ---------------------------------------------------------------------------


def start_timer(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    project_id: uuid.UUID,
    task_id: uuid.UUID | None = None,
    notes: str | None = None,
) -> PmTimeEntry:
    running = session.execute(
        select(PmTimeEntry.id).where(
            PmTimeEntry.tenant_id == tenant_id,
            PmTimeEntry.user_id == user_id,
            PmTimeEntry.is_running.is_(True),
        )
    ).first()
    if running is not None:
        raise AppError(
            code="TIMER_ALREADY_RUNNING",
            message="Stop your active timer before starting a new one.",
            status_code=status.HTTP_409_CONFLICT,
        )
    entry = PmTimeEntry(
        tenant_id=tenant_id,
        project_id=project_id,
        task_id=task_id,
        user_id=user_id,
        started_at=datetime.now(tz=UTC),
        is_running=True,
        notes=notes,
    )
    session.add(entry)
    session.flush()
    session.refresh(entry)
    session.commit()
    return entry


def stop_timer(
    session: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID, entry_id: uuid.UUID
) -> PmTimeEntry:
    entry = session.get(PmTimeEntry, entry_id)
    if entry is None or entry.tenant_id != tenant_id or entry.user_id != user_id:
        raise AppError(code="TIME_ENTRY_NOT_FOUND", message="Timer not found.", status_code=404)
    if not entry.is_running:
        return entry
    now = datetime.now(tz=UTC)
    entry.ended_at = now
    entry.is_running = False
    hrs = Decimal(str((now - entry.started_at).total_seconds())) / Decimal("3600")
    entry.duration_hours = hrs.quantize(Decimal("0.01"))
    session.flush()
    session.refresh(entry)
    session.commit()
    return entry


def log_manual_time(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ManualTimeCreate,
) -> PmTimeEntry:
    if payload.ended_at <= payload.started_at:
        raise AppError(
            code="INVALID_TIME_RANGE", message="end time must follow start time.", status_code=400
        )
    hrs = (
        Decimal(str((payload.ended_at - payload.started_at).total_seconds())) / Decimal("3600")
    ).quantize(Decimal("0.01"))
    entry = PmTimeEntry(
        tenant_id=tenant_id,
        project_id=payload.project_id,
        task_id=payload.task_id,
        user_id=user_id,
        started_at=payload.started_at,
        ended_at=payload.ended_at,
        duration_hours=hrs,
        hourly_rate=round_money(payload.hourly_rate),
        is_billable=payload.is_billable,
        is_running=False,
        notes=payload.notes,
    )
    session.add(entry)
    session.flush()
    session.refresh(entry)
    session.commit()
    return entry


def submit_timesheet(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    period_start: date,
    period_end: date,
) -> PmTimesheet:
    entries = (
        session.execute(
            select(PmTimeEntry).where(
                PmTimeEntry.tenant_id == tenant_id,
                PmTimeEntry.user_id == user_id,
                PmTimeEntry.is_running.is_(False),
                func.date(PmTimeEntry.started_at) >= period_start,
                func.date(PmTimeEntry.started_at) <= period_end,
            )
        )
        .scalars()
        .all()
    )
    total_h = sum((e.duration_hours for e in entries), Decimal("0.00"))
    billable_h = sum((e.duration_hours for e in entries if e.is_billable), Decimal("0.00"))
    ts = PmTimesheet(
        tenant_id=tenant_id,
        user_id=user_id,
        period_start=period_start,
        period_end=period_end,
        total_hours=total_h,
        billable_hours=billable_h,
        status="submitted",
        submitted_at=datetime.now(tz=UTC),
    )
    session.add(ts)
    session.flush()
    session.refresh(ts)
    session.commit()
    return ts


def decide_timesheet(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    approver_user_id: uuid.UUID,
    timesheet_id: uuid.UUID,
    decision: str,
    comments: str | None = None,
) -> PmTimesheet:
    ts = session.get(PmTimesheet, timesheet_id)
    if ts is None or ts.tenant_id != tenant_id:
        raise AppError(code="TIMESHEET_NOT_FOUND", message="Timesheet not found.", status_code=404)
    ts.status = "approved" if decision == "approve" else "rejected"
    session.add(
        PmTimesheetApproval(
            tenant_id=tenant_id,
            timesheet_id=ts.id,
            approver_user_id=approver_user_id,
            decision=ts.status,
            comments=comments,
        )
    )
    session.flush()
    session.refresh(ts)
    session.commit()
    return ts


def allocate_resource(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    start_date: date,
    end_date: date,
    allocation_percent: Decimal,
) -> tuple[PmResourceAllocation, bool]:
    existing = (
        session.execute(
            select(PmResourceAllocation.allocation_percent).where(
                PmResourceAllocation.tenant_id == tenant_id,
                PmResourceAllocation.user_id == user_id,
                PmResourceAllocation.start_date <= end_date,
                PmResourceAllocation.end_date >= start_date,
            )
        )
        .scalars()
        .all()
    )
    conflict = detect_resource_overallocation(list(existing), allocation_percent)
    rec = PmResourceAllocation(
        tenant_id=tenant_id,
        project_id=project_id,
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        allocation_percent=allocation_percent,
    )
    session.add(rec)
    session.flush()
    session.refresh(rec)
    session.commit()
    return rec, conflict


def record_project_cost(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: CostCreate,
) -> PmProjectCostRecord:
    """Record idempotent project cost linked to existing Phase 5/6 expenses (no double count)."""
    if payload.idempotency_key:
        dup = session.execute(
            select(PmProjectCostRecord).where(
                PmProjectCostRecord.tenant_id == tenant_id,
                PmProjectCostRecord.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if dup is not None:
            return dup
    rec = PmProjectCostRecord(
        tenant_id=tenant_id,
        project_id=project_id,
        cost_type=payload.cost_type,
        description=payload.description.strip(),
        amount=round_money(payload.amount),
        expense_id=payload.expense_id,
        idempotency_key=payload.idempotency_key,
        incurred_date=payload.incurred_date or date.today(),
        recorded_by=actor_user_id,
    )
    session.add(rec)
    session.flush()
    _log_activity(
        session,
        tenant_id,
        project_id,
        actor_user_id,
        "cost.recorded",
        f"{payload.cost_type}: {round_money(payload.amount)}",
    )
    session.refresh(rec)
    session.commit()
    return rec


def run_recurring_tasks_for_tenant(
    session: Session, tenant_id: uuid.UUID, as_of: date | None = None
) -> int:
    """Idempotently generate due recurring tasks without duplicates."""
    today = as_of or date.today()
    rules = (
        session.execute(
            select(PmRecurringTaskRule).where(
                PmRecurringTaskRule.tenant_id == tenant_id,
                PmRecurringTaskRule.is_active.is_(True),
            )
        )
        .scalars()
        .all()
    )
    created = 0
    for r in rules:
        if r.end_date and today > r.end_date:
            continue
        if r.last_generated_date == today:
            continue
        interval = (
            1
            if r.frequency == "daily"
            else 7
            if r.frequency == "weekly"
            else 30
            if r.frequency == "monthly"
            else r.interval_days
        )
        if r.last_generated_date and today < r.last_generated_date + timedelta(days=interval):
            continue
        tcode = next_document_number(session, tenant_id=tenant_id, doc_type="pm_task", prefix="TSK")
        session.add(
            PmProjectTask(
                tenant_id=tenant_id,
                project_id=r.project_id,
                task_code=tcode,
                title=f"{r.title} ({today.isoformat()})",
                assignee_user_id=r.assignee_user_id,
                due_date=today + timedelta(days=1),
            )
        )
        r.last_generated_date = today
        created += 1
    session.flush()
    session.commit()
    return created


def build_project_budget_report(
    session: Session, tenant_id: uuid.UUID, project_id: uuid.UUID
) -> dict[str, Any]:
    proj = session.get(PmProject, project_id)
    if proj is None or proj.tenant_id != tenant_id:
        raise AppError(code="PROJECT_NOT_FOUND", message="Project not found.", status_code=404)
    spent = session.scalar(
        select(func.coalesce(func.sum(PmProjectCostRecord.amount), 0)).where(
            PmProjectCostRecord.tenant_id == tenant_id,
            PmProjectCostRecord.project_id == project_id,
        )
    )
    return {
        "project_id": str(proj.id),
        "project_code": proj.project_code,
        "name": proj.name,
        "currency": proj.currency,
        "progress_percent": str(proj.progress_percent),
        **compute_budget_summary(proj.budget_total, Decimal(str(spent or 0))),
    }
