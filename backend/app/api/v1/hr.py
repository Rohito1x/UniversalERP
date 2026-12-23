"""Phase 8 HR Management, Attendance, Leave, ESS, Recruitment & Performance REST routes."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.database.session import get_db
from app.hr import service as hr_svc
from app.hr.models import (
    EmployeeShift,
    HrAttendanceRecord,
    InAppNotification,
    JobApplication,
    JobPosition,
    LeaveApplication,
    LeaveBalance,
    LeaveType,
    PerformanceCycle,
)
from app.reports.service import export_rows_csv

router = APIRouter(prefix="/hr", tags=["HR & Workforce"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> tuple[uuid.UUID, str]:
    return authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="employees",
        permission=perm,
    )


@router.get("/dashboard")
def hr_dashboard(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:read")
    return hr_svc.get_hr_dashboard(db, tid)


# Organization
@router.get("/departments", response_model=list[hr_svc.DepartmentOut])
def get_departments(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[hr_svc.DepartmentOut]:
    tid, _ = _auth(db, auth, "hr:read")
    return [hr_svc.DepartmentOut.model_validate(d) for d in hr_svc.list_departments(db, tid)]


@router.post(
    "/departments", response_model=hr_svc.DepartmentOut, status_code=status.HTTP_201_CREATED
)
def post_department(
    payload: hr_svc.DepartmentCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> hr_svc.DepartmentOut:
    tid, _ = _auth(db, auth, "hr:write")
    return hr_svc.DepartmentOut.model_validate(
        hr_svc.create_department(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@router.get("/designations")
def get_designations(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "hr:read")
    return [
        {"id": str(d.id), "code": d.code, "title": d.title, "level": d.level}
        for d in hr_svc.list_designations(db, tid)
    ]


@router.post("/designations", status_code=status.HTTP_201_CREATED)
def post_designation(
    payload: hr_svc.DesignationCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:write")
    d = hr_svc.create_designation(db, tenant_id=tid, payload=payload)
    return {"id": str(d.id), "code": d.code, "title": d.title}


# Employees
@router.get("/employees", response_model=list[hr_svc.EmployeeOut])
def get_employees(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[hr_svc.EmployeeOut]:
    tid, _ = _auth(db, auth, "hr:read")
    return [hr_svc.EmployeeOut.model_validate(e) for e in hr_svc.list_employees(db, tid)]


@router.post("/employees", response_model=hr_svc.EmployeeOut, status_code=status.HTTP_201_CREATED)
def post_employee(
    payload: hr_svc.EmployeeCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> hr_svc.EmployeeOut:
    tid, _ = _auth(db, auth, "hr:write")
    return hr_svc.EmployeeOut.model_validate(
        hr_svc.create_employee(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@router.post("/employees/{employee_id}/documents", status_code=status.HTTP_201_CREATED)
async def post_employee_document(
    employee_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    document_type: str = Query(..., min_length=2, max_length=64),
    file: UploadFile = File(...),
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:documents")
    raw = await file.read(15 * 1024 * 1024)
    doc = hr_svc.upload_employee_document(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        employee_id=employee_id,
        document_type=document_type,
        raw_bytes=raw,
        raw_filename=file.filename,
    )
    return {
        "id": str(doc.id),
        "filename": doc.original_filename,
        "document_type": doc.document_type,
    }


# Shifts & Attendance
@router.get("/shifts")
def get_shifts(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "hr:read")
    rows = db.execute(select(EmployeeShift).where(EmployeeShift.tenant_id == tid)).scalars().all()
    return [
        {
            "id": str(s.id),
            "code": s.code,
            "name": s.name,
            "start_time": s.start_time.isoformat(),
            "end_time": s.end_time.isoformat(),
            "is_overnight": s.is_overnight,
        }
        for s in rows
    ]


@router.post("/shifts", status_code=status.HTTP_201_CREATED)
def post_shift(
    payload: hr_svc.ShiftCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:write")
    s = hr_svc.create_shift(db, tenant_id=tid, payload=payload)
    return {"id": str(s.id), "code": s.code, "name": s.name}


@router.get("/attendance")
def get_attendance(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "hr:read")
    rows = (
        db.execute(
            select(HrAttendanceRecord)
            .where(HrAttendanceRecord.tenant_id == tid)
            .order_by(HrAttendanceRecord.attendance_date.desc())
            .limit(200)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(a.id),
            "employee_id": str(a.employee_id),
            "attendance_date": a.attendance_date.isoformat(),
            "worked_hours": str(a.worked_hours),
            "overtime_hours": str(a.overtime_hours),
            "late_minutes": a.late_minutes,
            "status": a.status,
        }
        for a in rows
    ]


@router.post("/attendance", status_code=status.HTTP_201_CREATED)
def post_attendance(
    payload: hr_svc.AttendanceLogCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:write")
    a = hr_svc.record_hr_attendance(db, tenant_id=tid, payload=payload)
    return {
        "id": str(a.id),
        "worked_hours": str(a.worked_hours),
        "overtime_hours": str(a.overtime_hours),
        "late_minutes": a.late_minutes,
        "status": a.status,
    }


# Leave Management
@router.get("/leave-types")
def get_leave_types(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "hr:read")
    rows = db.execute(select(LeaveType).where(LeaveType.tenant_id == tid)).scalars().all()
    return [
        {
            "id": str(lt.id),
            "code": lt.code,
            "name": lt.name,
            "is_paid": lt.is_paid,
            "annual_days": str(lt.annual_days),
        }
        for lt in rows
    ]


@router.post("/leave-types", status_code=status.HTTP_201_CREATED)
def post_leave_type(
    payload: hr_svc.LeaveTypeCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:write")
    lt = hr_svc.create_leave_type(db, tenant_id=tid, payload=payload)
    return {"id": str(lt.id), "code": lt.code, "name": lt.name}


@router.get("/leaves")
def get_leaves(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "hr:read")
    rows = (
        db.execute(
            select(LeaveApplication)
            .where(LeaveApplication.tenant_id == tid)
            .order_by(LeaveApplication.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(la.id),
            "employee_id": str(la.employee_id),
            "start_date": la.start_date.isoformat(),
            "end_date": la.end_date.isoformat(),
            "total_days": str(la.total_days),
            "status": la.status,
            "reason": la.reason,
        }
        for la in rows
    ]


@router.post("/leaves/apply", status_code=status.HTTP_201_CREATED)
def post_leave_apply(
    payload: hr_svc.LeaveApplyRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:self")
    emp_id = (
        payload.employee_id
        if payload.employee_id is not None
        else hr_svc.get_employee_for_user(db, tenant_id=tid, user_id=auth.user.id).id
    )
    la = hr_svc.apply_leave(
        db, tenant_id=tid, actor_user_id=auth.user.id, employee_id=emp_id, payload=payload
    )
    return {"id": str(la.id), "total_days": str(la.total_days), "status": la.status}


@router.post("/leaves/{application_id}/decide")
def post_leave_decide(
    application_id: uuid.UUID,
    payload: hr_svc.LeaveDecisionRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:leave_approve")
    la = hr_svc.decide_leave(
        db,
        tenant_id=tid,
        approver_user_id=auth.user.id,
        application_id=application_id,
        payload=payload,
    )
    return {"id": str(la.id), "status": la.status}


# Self-Service Portal
@router.get("/me/profile", response_model=hr_svc.EmployeeOut)
def get_my_profile(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> hr_svc.EmployeeOut:
    tid, _ = _auth(db, auth, "hr:self")
    return hr_svc.EmployeeOut.model_validate(
        hr_svc.get_employee_for_user(db, tenant_id=tid, user_id=auth.user.id)
    )


@router.get("/me/leave-balances")
def get_my_leave_balances(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "hr:self")
    emp = hr_svc.get_employee_for_user(db, tenant_id=tid, user_id=auth.user.id)
    bals = (
        db.execute(
            select(LeaveBalance).where(
                LeaveBalance.tenant_id == tid, LeaveBalance.employee_id == emp.id
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "leave_type_id": str(b.leave_type_id),
            "year": b.year,
            "allocated_days": str(b.allocated_days),
            "used_days": str(b.used_days),
            "remaining_days": str(b.remaining_days),
        }
        for b in bals
    ]


@router.get("/me/notifications")
def get_my_notifications(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "hr:self")
    rows = (
        db.execute(
            select(InAppNotification)
            .where(
                InAppNotification.tenant_id == tid,
                InAppNotification.recipient_user_id == auth.user.id,
            )
            .order_by(InAppNotification.created_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(n.id),
            "event_type": n.event_type,
            "title": n.title,
            "message": n.message,
            "is_read": n.is_read,
        }
        for n in rows
    ]


# Recruitment & Performance
@router.post("/jobs", status_code=status.HTTP_201_CREATED)
def post_job_position(
    payload: hr_svc.JobPositionCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:write")
    jp = JobPosition(
        tenant_id=tid,
        title=payload.title.strip(),
        department_id=payload.department_id,
        description=payload.description,
        openings=payload.openings,
    )
    db.add(jp)
    db.flush()
    db.refresh(jp)
    db.commit()
    return {"id": str(jp.id), "title": jp.title, "status": jp.status}


@router.post("/applications", status_code=status.HTTP_201_CREATED)
def post_job_application(
    payload: hr_svc.JobApplicationCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:write")
    ja = JobApplication(
        tenant_id=tid,
        position_id=payload.position_id,
        candidate_name=payload.candidate_name.strip(),
        candidate_email=payload.candidate_email.strip(),
        phone=payload.phone,
    )
    db.add(ja)
    db.flush()
    db.refresh(ja)
    db.commit()
    return {"id": str(ja.id), "candidate_name": ja.candidate_name, "status": ja.status}


@router.post("/applications/{application_id}/hire", response_model=hr_svc.EmployeeOut)
def post_hire_candidate(
    application_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    basic_salary: Decimal = Query(default=Decimal("0"), ge=0),
) -> hr_svc.EmployeeOut:
    tid, _ = _auth(db, auth, "hr:write")
    return hr_svc.EmployeeOut.model_validate(
        hr_svc.convert_candidate_to_employee(
            db,
            tenant_id=tid,
            actor_user_id=auth.user.id,
            application_id=application_id,
            basic_salary=basic_salary,
        )
    )


@router.post("/performance/cycles", status_code=status.HTTP_201_CREATED)
def post_perf_cycle(
    payload: hr_svc.PerformanceCycleCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "hr:write")
    pc = PerformanceCycle(
        tenant_id=tid,
        name=payload.name.strip(),
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    db.add(pc)
    db.flush()
    db.refresh(pc)
    db.commit()
    return {"id": str(pc.id), "name": pc.name}


# Reports
@router.get("/reports/employees-export")
def export_employees_csv(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid, _ = _auth(db, auth, "hr:reports_export")
    emps = hr_svc.list_employees(db, tid)
    rows = [
        [e.employee_code, e.full_name, e.employment_type, e.joining_date.isoformat(), e.status]
        for e in emps
    ]
    data = export_rows_csv(["Code", "Name", "Type", "Joining Date", "Status"], rows)
    return Response(
        content=data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="employees.csv"'},
    )
