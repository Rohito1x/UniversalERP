"""Phase 10 REST APIs: /api/v1/projects/*, /api/v1/dms/*, /api/v1/collab/*, /api/v1/workflows/*."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.business.storage import assert_key_belongs_to_tenant, get_object_storage
from app.core.erp_deps import has_erp_permission
from app.core.exceptions import AppError
from app.database.session import get_db
from app.dms import service as dms_svc
from app.dms.models import (
    CollabConversation,
    CollabMessage,
    DmsDocument,
    DmsDocumentAccessLog,
    DmsDocumentVersion,
)
from app.projects import service as pm_svc
from app.projects.models import (
    PmActivityLog,
    PmProject,
    PmProjectMilestone,
    PmProjectTask,
    PmRecurringTaskRule,
    PmTaskDependency,
    PmTimeEntry,
    PmTimesheet,
)
from app.reports.service import export_rows_csv
from app.tenants.service import resolve_authorized_tenant
from app.workflows import service as wf_svc
from app.workflows.models import WfDefinition, WfExecution

pm_router = APIRouter(prefix="/projects", tags=["Project Management"])
dms_router = APIRouter(prefix="/dms", tags=["Document Management"])
collab_router = APIRouter(prefix="/collab", tags=["Internal Collaboration"])
wf_router = APIRouter(prefix="/workflows", tags=["Business Workflows"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> tuple[uuid.UUID, str]:
    tenant, membership = resolve_authorized_tenant(
        db, user_id=auth.user.id, tenant_id=require_active_tenant_id(auth)
    )
    if not has_erp_permission(membership.membership_role, perm):
        raise AppError(
            code="PERMISSION_DENIED",
            message=f"Role '{membership.membership_role}' lacks permission '{perm}'.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return tenant.id, membership.membership_role


class TaskStatusIn(BaseModel):
    status: str
    completion_percent: Decimal | None = None


class TimesheetSubmitIn(BaseModel):
    period_start: date
    period_end: date


class TimesheetDecisionIn(BaseModel):
    decision: str
    comments: str | None = None


class AllocationIn(BaseModel):
    user_id: uuid.UUID
    start_date: date
    end_date: date
    allocation_percent: Decimal


class DocApprovalIn(BaseModel):
    decision: str
    comments: str | None = None


class SigRequestIn(BaseModel):
    signer_email: str


# ---------------------------------------------------------------------------
# Projects, Tasks, Milestones, Dependencies, Time, Budgets & Reports
# ---------------------------------------------------------------------------


@pm_router.get("/dashboard")
def pm_dashboard(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:read")
    return pm_svc.get_pm_dashboard(db, tid)


@pm_router.get("")
def list_projects(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _role = _auth(db, auth, "pm:read")
    rows = (
        db.execute(
            select(PmProject)
            .where(PmProject.tenant_id == tid)
            .order_by(PmProject.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(p.id),
            "project_code": p.project_code,
            "name": p.name,
            "project_type": p.project_type,
            "status": p.status,
            "priority": p.priority,
            "budget_total": str(p.budget_total),
            "progress_percent": str(p.progress_percent),
            "is_private": p.is_private,
            "expected_end_date": p.expected_end_date.isoformat() if p.expected_end_date else None,
        }
        for p in rows
    ]


@pm_router.post("", status_code=status.HTTP_201_CREATED)
def post_project(
    payload: pm_svc.ProjectCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:write")
    p = pm_svc.create_project(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(p.id), "project_code": p.project_code, "name": p.name}


@pm_router.post("/{project_id}/members", status_code=status.HTTP_201_CREATED)
def post_member(
    project_id: uuid.UUID,
    payload: pm_svc.MemberAdd,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:team_manage")
    m = pm_svc.add_project_member(
        db, tenant_id=tid, actor_user_id=auth.user.id, project_id=project_id, payload=payload
    )
    return {"id": str(m.id), "user_id": str(m.user_id), "role_name": m.role_name}


@pm_router.get("/{project_id}/tasks")
def list_tasks(
    project_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, role = _auth(db, auth, "pm:read")
    pm_svc._assert_project_access(db, tid, project_id, auth.user.id, role)
    rows = (
        db.execute(
            select(PmProjectTask).where(
                PmProjectTask.tenant_id == tid, PmProjectTask.project_id == project_id
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(t.id),
            "task_code": t.task_code,
            "title": t.title,
            "status": t.status,
            "priority": t.priority,
            "completion_percent": str(t.completion_percent),
            "start_date": t.start_date.isoformat() if t.start_date else None,
            "due_date": t.due_date.isoformat() if t.due_date else None,
        }
        for t in rows
    ]


@pm_router.post("/{project_id}/tasks", status_code=status.HTTP_201_CREATED)
def post_task(
    project_id: uuid.UUID,
    payload: pm_svc.TaskCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, role = _auth(db, auth, "pm:write")
    pm_svc._assert_project_access(db, tid, project_id, auth.user.id, role)
    t = pm_svc.create_task(
        db, tenant_id=tid, actor_user_id=auth.user.id, project_id=project_id, payload=payload
    )
    return {"id": str(t.id), "task_code": t.task_code, "status": t.status}


@pm_router.post("/tasks/{task_id}/status")
def post_task_status(
    task_id: uuid.UUID,
    payload: TaskStatusIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:write")
    t = pm_svc.update_task_status(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        task_id=task_id,
        new_status=payload.status,
        completion_percent=payload.completion_percent,
    )
    return {"id": str(t.id), "status": t.status, "completion_percent": str(t.completion_percent)}


@pm_router.post("/{project_id}/milestones", status_code=status.HTTP_201_CREATED)
def post_milestone(
    project_id: uuid.UUID,
    payload: pm_svc.MilestoneCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:write")
    ms = pm_svc.create_milestone(
        db, tenant_id=tid, actor_user_id=auth.user.id, project_id=project_id, payload=payload
    )
    return {"id": str(ms.id), "title": ms.title}


@pm_router.get("/{project_id}/milestones")
def list_milestones(
    project_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "pm:read")
    rows = (
        db.execute(
            select(PmProjectMilestone).where(
                PmProjectMilestone.tenant_id == tid, PmProjectMilestone.project_id == project_id
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(m.id),
            "title": m.title,
            "target_date": m.target_date.isoformat(),
            "status": m.status,
        }
        for m in rows
    ]


@pm_router.post("/{project_id}/dependencies", status_code=status.HTTP_201_CREATED)
def post_dependency(
    project_id: uuid.UUID,
    payload: pm_svc.DependencyCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:write")
    dep = pm_svc.add_task_dependency(db, tenant_id=tid, project_id=project_id, payload=payload)
    return {"id": str(dep.id), "dependency_type": dep.dependency_type}


@pm_router.get("/{project_id}/dependencies")
def list_dependencies(
    project_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "pm:read")
    rows = (
        db.execute(
            select(PmTaskDependency).where(
                PmTaskDependency.tenant_id == tid, PmTaskDependency.project_id == project_id
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(d.id),
            "predecessor_task_id": str(d.predecessor_task_id),
            "successor_task_id": str(d.successor_task_id),
            "type": d.dependency_type,
        }
        for d in rows
    ]


@pm_router.post("/{project_id}/time/start", status_code=status.HTTP_201_CREATED)
def post_start_timer(
    project_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    task_id: uuid.UUID | None = Query(default=None),
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:time_entry")
    e = pm_svc.start_timer(
        db, tenant_id=tid, user_id=auth.user.id, project_id=project_id, task_id=task_id
    )
    return {"id": str(e.id), "is_running": e.is_running, "started_at": e.started_at.isoformat()}


@pm_router.post("/time/{entry_id}/stop")
def post_stop_timer(
    entry_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:time_entry")
    e = pm_svc.stop_timer(db, tenant_id=tid, user_id=auth.user.id, entry_id=entry_id)
    return {"id": str(e.id), "duration_hours": str(e.duration_hours), "is_running": e.is_running}


@pm_router.post("/time/manual", status_code=status.HTTP_201_CREATED)
def post_manual_time(
    payload: pm_svc.ManualTimeCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:time_entry")
    e = pm_svc.log_manual_time(db, tenant_id=tid, user_id=auth.user.id, payload=payload)
    return {"id": str(e.id), "duration_hours": str(e.duration_hours)}


@pm_router.get("/time")
def list_time_entries(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "pm:read")
    rows = (
        db.execute(
            select(PmTimeEntry)
            .where(PmTimeEntry.tenant_id == tid)
            .order_by(PmTimeEntry.started_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(e.id),
            "project_id": str(e.project_id),
            "duration_hours": str(e.duration_hours),
            "is_running": e.is_running,
            "is_billable": e.is_billable,
        }
        for e in rows
    ]


@pm_router.post("/timesheets/submit", status_code=status.HTTP_201_CREATED)
def post_submit_timesheet(
    payload: TimesheetSubmitIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:time_entry")
    ts = pm_svc.submit_timesheet(
        db,
        tenant_id=tid,
        user_id=auth.user.id,
        period_start=payload.period_start,
        period_end=payload.period_end,
    )
    return {"id": str(ts.id), "total_hours": str(ts.total_hours), "status": ts.status}


@pm_router.get("/timesheets")
def list_timesheets(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "pm:read")
    rows = db.execute(select(PmTimesheet).where(PmTimesheet.tenant_id == tid)).scalars().all()
    return [
        {
            "id": str(t.id),
            "period_start": t.period_start.isoformat(),
            "period_end": t.period_end.isoformat(),
            "total_hours": str(t.total_hours),
            "status": t.status,
        }
        for t in rows
    ]


@pm_router.post("/timesheets/{timesheet_id}/decide")
def post_decide_timesheet(
    timesheet_id: uuid.UUID,
    payload: TimesheetDecisionIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:timesheet_approve")
    ts = pm_svc.decide_timesheet(
        db,
        tenant_id=tid,
        approver_user_id=auth.user.id,
        timesheet_id=timesheet_id,
        decision=payload.decision,
        comments=payload.comments,
    )
    return {"id": str(ts.id), "status": ts.status}


@pm_router.post("/{project_id}/allocations", status_code=status.HTTP_201_CREATED)
def post_allocation(
    project_id: uuid.UUID,
    payload: AllocationIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:team_manage")
    rec, conflict = pm_svc.allocate_resource(
        db,
        tenant_id=tid,
        project_id=project_id,
        user_id=payload.user_id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        allocation_percent=payload.allocation_percent,
    )
    return {"id": str(rec.id), "overallocation_warning": conflict}


@pm_router.post("/{project_id}/costs", status_code=status.HTTP_201_CREATED)
def post_cost(
    project_id: uuid.UUID,
    payload: pm_svc.CostCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:budget_write")
    rec = pm_svc.record_project_cost(
        db, tenant_id=tid, actor_user_id=auth.user.id, project_id=project_id, payload=payload
    )
    return {"id": str(rec.id), "amount": str(rec.amount)}


@pm_router.get("/{project_id}/budget")
def get_budget_report(
    project_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:budget_read")
    return pm_svc.build_project_budget_report(db, tid, project_id)


@pm_router.post("/recurring-rules", status_code=status.HTTP_201_CREATED)
def post_recurring_rule(
    payload: pm_svc.RecurringRuleCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "pm:write")
    r = PmRecurringTaskRule(tenant_id=tid, **payload.model_dump())
    db.add(r)
    db.flush()
    db.refresh(r)
    db.commit()
    return {"id": str(r.id), "frequency": r.frequency}


@pm_router.get("/{project_id}/activity")
def list_activity(
    project_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, role = _auth(db, auth, "pm:read")
    pm_svc._assert_project_access(db, tid, project_id, auth.user.id, role)
    rows = (
        db.execute(
            select(PmActivityLog)
            .where(PmActivityLog.tenant_id == tid, PmActivityLog.project_id == project_id)
            .order_by(PmActivityLog.created_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(a.id),
            "event_type": a.event_type,
            "summary": a.summary,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@pm_router.get("/reports/export-csv")
def export_projects_csv(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid, _ = _auth(db, auth, "pm:reports_export")
    rows = db.execute(select(PmProject).where(PmProject.tenant_id == tid)).scalars().all()
    data = export_rows_csv(
        ["project_code", "name", "type", "status", "priority", "budget_total", "progress_percent"],
        [
            [
                p.project_code,
                p.name,
                p.project_type,
                p.status,
                p.priority,
                str(p.budget_total),
                str(p.progress_percent),
            ]
            for p in rows
        ],
    )
    return Response(
        content=data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="projects.csv"'},
    )


# ---------------------------------------------------------------------------
# DMS, Versioning, Approvals & E-Signature Foundation
# ---------------------------------------------------------------------------


@dms_router.post("/folders", status_code=status.HTTP_201_CREATED)
def post_folder(
    payload: dms_svc.FolderCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "dms:write")
    f = dms_svc.create_folder(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(f.id), "name": f.name}


@dms_router.get("/documents")
def list_documents(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    project_id: uuid.UUID | None = Query(default=None),
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "dms:read")
    q = select(DmsDocument).where(DmsDocument.tenant_id == tid)
    if project_id:
        q = q.where(DmsDocument.project_id == project_id)
    rows = db.execute(q.order_by(DmsDocument.created_at.desc())).scalars().all()
    return [
        {
            "id": str(d.id),
            "title": d.title,
            "category": d.category,
            "current_version": d.current_version,
            "approval_status": d.approval_status,
        }
        for d in rows
    ]


@dms_router.post("/documents/upload", status_code=status.HTTP_201_CREATED)
async def upload_doc(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
    title: str | None = Query(default=None),
    category: str = Query(default="general"),
    project_id: uuid.UUID | None = Query(default=None),
    document_id: uuid.UUID | None = Query(default=None),
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "dms:write")
    raw = await file.read()
    doc, ver = dms_svc.upload_document_version(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        raw_bytes=raw,
        filename=file.filename or "document.pdf",
        title=title,
        document_id=document_id,
        project_id=project_id,
        category=category,
    )
    return {
        "document_id": str(doc.id),
        "version_number": ver.version_number,
        "sha256": ver.sha256_checksum,
    }


@dms_router.get("/documents/{document_id}/download")
def download_doc(
    document_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid, _ = _auth(db, auth, "dms:read")
    doc = db.get(DmsDocument, document_id)
    if doc is None or doc.tenant_id != tid:
        raise AppError(code="DOCUMENT_NOT_FOUND", message="Document not found.", status_code=404)
    ver = db.execute(
        select(DmsDocumentVersion).where(
            DmsDocumentVersion.tenant_id == tid,
            DmsDocumentVersion.document_id == doc.id,
            DmsDocumentVersion.version_number == doc.current_version,
        )
    ).scalar_one_or_none()
    if ver is None:
        raise AppError(code="VERSION_MISSING", message="Document version missing.", status_code=404)
    assert_key_belongs_to_tenant(ver.storage_key, tid)
    data = get_object_storage().get_object(key=ver.storage_key)
    db.add(
        DmsDocumentAccessLog(
            tenant_id=tid,
            document_id=doc.id,
            actor_user_id=auth.user.id,
            action=f"download_v{ver.version_number}",
        )
    )
    db.commit()
    return Response(
        content=data,
        media_type=ver.content_type,
        headers={"Content-Disposition": f'attachment; filename="{ver.filename}"'},
    )


@dms_router.post("/documents/{document_id}/approve")
def post_doc_approve(
    document_id: uuid.UUID,
    payload: DocApprovalIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "dms:approve")
    doc = dms_svc.decide_document_approval(
        db,
        tenant_id=tid,
        approver_user_id=auth.user.id,
        document_id=document_id,
        decision=payload.decision,
        comments=payload.comments,
    )
    return {"id": str(doc.id), "approval_status": doc.approval_status}


@dms_router.post("/documents/{document_id}/signature-request", status_code=status.HTTP_201_CREATED)
def post_sig_request(
    document_id: uuid.UUID,
    payload: SigRequestIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "dms:approve")
    req = dms_svc.create_signature_request(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        document_id=document_id,
        signer_email=payload.signer_email,
    )
    return {
        "id": str(req.id),
        "provider_status": req.provider_status,
        "document_sha256": req.document_sha256,
    }


# ---------------------------------------------------------------------------
# Internal Collaboration
# ---------------------------------------------------------------------------


@collab_router.get("/conversations")
def list_conversations(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "collab:read")
    rows = (
        db.execute(select(CollabConversation).where(CollabConversation.tenant_id == tid))
        .scalars()
        .all()
    )
    return [{"id": str(c.id), "title": c.title, "channel_type": c.channel_type} for c in rows]


@collab_router.post("/conversations", status_code=status.HTTP_201_CREATED)
def post_conversation(
    payload: dms_svc.ConversationCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "collab:write")
    c = dms_svc.create_conversation(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(c.id), "title": c.title}


@collab_router.get("/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "collab:read")
    rows = (
        db.execute(
            select(CollabMessage)
            .where(CollabMessage.tenant_id == tid, CollabMessage.conversation_id == conversation_id)
            .order_by(CollabMessage.created_at.asc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(m.id),
            "body": m.body,
            "is_deleted": m.is_deleted,
            "created_at": m.created_at.isoformat(),
        }
        for m in rows
    ]


@collab_router.post(
    "/conversations/{conversation_id}/messages", status_code=status.HTTP_201_CREATED
)
def post_collab_message(
    conversation_id: uuid.UUID,
    payload: dms_svc.MessageCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "collab:write")
    m = dms_svc.post_message(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        conversation_id=conversation_id,
        payload=payload,
    )
    return {"id": str(m.id), "body": m.body}


# ---------------------------------------------------------------------------
# Reusable Declarative Business Workflows
# ---------------------------------------------------------------------------


@wf_router.get("/definitions")
def list_wf_defs(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "wf:read")
    rows = db.execute(select(WfDefinition).where(WfDefinition.tenant_id == tid)).scalars().all()
    return [
        {"id": str(d.id), "code": d.code, "name": d.name, "entity_type": d.entity_type}
        for d in rows
    ]


@wf_router.post("/definitions", status_code=status.HTTP_201_CREATED)
def post_wf_def(
    payload: wf_svc.WorkflowDefCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "wf:manage")
    d, v = wf_svc.create_workflow_definition(
        db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload
    )
    return {"definition_id": str(d.id), "version_id": str(v.id), "code": d.code}


@wf_router.get("/executions")
def list_wf_execs(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "wf:read")
    rows = (
        db.execute(
            select(WfExecution)
            .where(WfExecution.tenant_id == tid)
            .order_by(WfExecution.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(e.id),
            "entity_type": e.entity_type,
            "entity_id": e.entity_id,
            "current_stage_order": e.current_stage_order,
            "status": e.status,
        }
        for e in rows
    ]


@wf_router.post("/executions", status_code=status.HTTP_201_CREATED)
def post_wf_exec(
    payload: wf_svc.WorkflowStartIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "wf:read")
    ex, dup = wf_svc.start_workflow_execution(
        db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload
    )
    return {"id": str(ex.id), "status": ex.status, "duplicate_reused": dup}


@wf_router.post("/executions/{execution_id}/decide")
def post_wf_decide(
    execution_id: uuid.UUID,
    payload: wf_svc.WorkflowDecisionIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "wf:approve")
    ex = wf_svc.decide_workflow_step(
        db, tenant_id=tid, actor_user_id=auth.user.id, execution_id=execution_id, payload=payload
    )
    return {"id": str(ex.id), "status": ex.status, "current_stage_order": ex.current_stage_order}
