"""Phase 8 HR services: org, employees, shifts, attendance, leave, ESS, recruitment & reports."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.business.file_security import validate_and_sanitize_document
from app.business.storage import ObjectStorageBackend, get_object_storage
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.core.sequences import next_document_number
from app.hr.models import (
    Department,
    Designation,
    Employee,
    EmployeeDocument,
    EmployeeEmploymentHistory,
    EmployeeProfile,
    EmployeeSalaryHistory,
    EmployeeShift,
    HrAttendanceRecord,
    HrAuditLog,
    HrSettings,
    InAppNotification,
    JobApplication,
    JobPosition,
    LeaveApplication,
    LeaveApproval,
    LeaveBalance,
    LeaveType,
    OnboardingTask,
)


def log_hr_audit(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        HrAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
        )
    )


def notify_user(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    recipient_user_id: uuid.UUID | None,
    event_type: str,
    title: str,
    message: str,
) -> None:
    if recipient_user_id is None:
        return
    session.add(
        InAppNotification(
            tenant_id=tenant_id,
            recipient_user_id=recipient_user_id,
            event_type=event_type,
            title=title[:180],
            message=message,
        )
    )


# ---------------------------------------------------------------------------
# Pure calculation helpers (also unit-tested directly)
# ---------------------------------------------------------------------------


def compute_shift_attendance_metrics(
    *,
    attendance_date: date,
    check_in_at: datetime,
    check_out_at: datetime,
    shift_start: time,
    shift_end: time,
    is_overnight: bool,
    grace_minutes: int = 15,
    break_minutes: int = 60,
    standard_hours: Decimal = Decimal("8.00"),
) -> tuple[Decimal, Decimal, int, int, str]:
    """Return ``(worked_hours, overtime_hours, late_minutes, early_leave_minutes, status)``."""
    end_dt = check_out_at
    if end_dt < check_in_at:
        end_dt = end_dt + timedelta(days=1)

    total_minutes = max(
        0, int((end_dt - check_in_at).total_seconds() // 60) - max(0, break_minutes)
    )
    worked = (Decimal(total_minutes) / Decimal("60")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    overtime = max(Decimal("0.00"), (worked - standard_hours).quantize(Decimal("0.01")))

    tz = check_in_at.tzinfo or UTC
    sched_start = datetime.combine(attendance_date, shift_start, tzinfo=tz)
    sched_end_date = attendance_date + timedelta(days=1) if is_overnight else attendance_date
    sched_end = datetime.combine(sched_end_date, shift_end, tzinfo=tz)

    raw_late = int((check_in_at - sched_start).total_seconds() // 60)
    late_mins = raw_late if raw_late > grace_minutes else 0
    raw_early = int((sched_end - end_dt).total_seconds() // 60)
    early_mins = raw_early if raw_early > 0 else 0

    status = "late" if late_mins > 0 else "present"
    if worked < (standard_hours / Decimal("2")):
        status = "half_day"
    return worked, overtime, late_mins, early_mins, status


def count_leave_days(start_date: date, end_date: date) -> Decimal:
    if end_date < start_date:
        raise ValueError("Leave end_date must be >= start_date.")
    return Decimal((end_date - start_date).days + 1).quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------


class DepartmentCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=140)
    parent_id: uuid.UUID | None = None


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    parent_id: uuid.UUID | None
    is_active: bool


class DesignationCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    title: str = Field(..., min_length=1, max_length=140)
    level: int = Field(default=1, ge=1, le=20)


class EmployeeCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=180)
    user_id: uuid.UUID | None = None
    work_email: str | None = None
    phone: str | None = None
    department_id: uuid.UUID | None = None
    designation_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None
    branch_name: str | None = None
    employment_type: str = Field(
        default="full_time",
        pattern="^(full_time|part_time|contract|intern|temporary)$",
    )
    joining_date: date | None = None
    basic_salary: Decimal = Field(default=Decimal("0"), ge=0)
    pan_number: str | None = None
    ssf_number: str | None = None
    pf_number: str | None = None
    tax_filing_status: str = Field(default="single", pattern="^(single|married)$")


class EmployeeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    employee_code: str
    user_id: uuid.UUID | None
    full_name: str
    work_email: str | None
    phone: str | None
    department_id: uuid.UUID | None
    designation_id: uuid.UUID | None
    branch_name: str | None
    employment_type: str
    joining_date: date
    basic_salary: Decimal
    pan_number: str | None
    status: str


class ShiftCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=120)
    start_time: time
    end_time: time
    is_overnight: bool = False
    grace_minutes: int = Field(default=15, ge=0, le=120)
    break_minutes: int = Field(default=60, ge=0, le=240)
    standard_hours: Decimal = Field(default=Decimal("8.00"), gt=0, le=24)


class AttendanceLogCreate(BaseModel):
    employee_id: uuid.UUID
    shift_id: uuid.UUID | None = None
    attendance_date: date
    check_in_at: datetime | None = None
    check_out_at: datetime | None = None
    status: str | None = Field(
        default=None,
        pattern="^(present|absent|late|half_day|on_leave|holiday|weekend)$",
    )
    notes: str | None = None


class LeaveTypeCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=120)
    is_paid: bool = True
    annual_days: Decimal = Field(default=Decimal("12.00"), ge=0, le=365)
    requires_document: bool = False


class LeaveApplyRequest(BaseModel):
    employee_id: uuid.UUID | None = None
    leave_type_id: uuid.UUID
    start_date: date
    end_date: date
    reason: str = Field(..., min_length=2)


class LeaveDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    comments: str | None = None


class HrRequestCreate(BaseModel):
    request_type: str = Field(..., min_length=2, max_length=48)
    subject: str = Field(..., min_length=2, max_length=200)
    payload: dict[str, Any] = Field(default_factory=dict)


class JobPositionCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    department_id: uuid.UUID | None = None
    description: str | None = None
    openings: int = Field(default=1, ge=1, le=500)


class JobApplicationCreate(BaseModel):
    position_id: uuid.UUID
    candidate_name: str = Field(..., min_length=1, max_length=160)
    candidate_email: str = Field(..., min_length=3, max_length=240)
    phone: str | None = None


class PerformanceCycleCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    start_date: date
    end_date: date


class PerformanceReviewCreate(BaseModel):
    cycle_id: uuid.UUID
    employee_id: uuid.UUID
    self_rating: Decimal | None = Field(default=None, ge=0, le=5)
    manager_rating: Decimal | None = Field(default=None, ge=0, le=5)
    comments: str | None = None


# ---------------------------------------------------------------------------
# 8A: Organization & Employee CRUD
# ---------------------------------------------------------------------------


def get_hr_settings(session: Session, tenant_id: uuid.UUID) -> HrSettings:
    s = session.execute(
        select(HrSettings).where(HrSettings.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if s is None:
        s = HrSettings(tenant_id=tenant_id)
        session.add(s)
        session.flush()
    return s


def create_department(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: DepartmentCreate
) -> Department:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(Department.id).where(Department.tenant_id == tenant_id, Department.code == code)
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="DEPARTMENT_EXISTS", message="Department code exists.", status_code=409)
    d = Department(
        tenant_id=tenant_id,
        code=code,
        name=payload.name.strip(),
        parent_id=payload.parent_id,
    )
    session.add(d)
    session.flush()
    log_hr_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="department.created",
        resource_type="department",
        resource_id=str(d.id),
    )
    session.flush()
    session.refresh(d)
    session.commit()
    return d


def list_departments(session: Session, tenant_id: uuid.UUID) -> list[Department]:
    return list(
        session.execute(
            select(Department).where(Department.tenant_id == tenant_id).order_by(Department.code)
        )
        .scalars()
        .all()
    )


def create_designation(
    session: Session, *, tenant_id: uuid.UUID, payload: DesignationCreate
) -> Designation:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(Designation.id).where(Designation.tenant_id == tenant_id, Designation.code == code)
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="DESIGNATION_EXISTS", message="Designation code exists.", status_code=409
        )
    d = Designation(
        tenant_id=tenant_id, code=code, title=payload.title.strip(), level=payload.level
    )
    session.add(d)
    session.flush()
    session.refresh(d)
    session.commit()
    return d


def list_designations(session: Session, tenant_id: uuid.UUID) -> list[Designation]:
    return list(
        session.execute(
            select(Designation)
            .where(Designation.tenant_id == tenant_id)
            .order_by(Designation.level, Designation.title)
        )
        .scalars()
        .all()
    )


def create_employee_internal(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: EmployeeCreate,
) -> Employee:
    cfg = get_hr_settings(session, tenant_id)
    emp_code = next_document_number(
        session,
        tenant_id=tenant_id,
        doc_type="employee",
        prefix=cfg.employee_id_prefix,
        pad=cfg.employee_id_pad,
    )
    join_d = payload.joining_date or date.today()
    prob_end = join_d + timedelta(days=30 * cfg.default_probation_months)
    basic = round_money(payload.basic_salary)

    emp = Employee(
        tenant_id=tenant_id,
        user_id=payload.user_id,
        employee_code=emp_code,
        full_name=payload.full_name.strip(),
        work_email=payload.work_email,
        phone=payload.phone,
        department_id=payload.department_id,
        designation_id=payload.designation_id,
        manager_id=payload.manager_id,
        branch_name=payload.branch_name,
        employment_type=payload.employment_type,
        joining_date=join_d,
        probation_end_date=prob_end,
        basic_salary=basic,
        pan_number=payload.pan_number,
        ssf_number=payload.ssf_number,
        pf_number=payload.pf_number,
        status="active",
    )
    session.add(emp)
    session.flush()
    session.add(
        EmployeeProfile(
            tenant_id=tenant_id,
            employee_id=emp.id,
            tax_filing_status=payload.tax_filing_status,
        )
    )
    session.add(
        EmployeeEmploymentHistory(
            tenant_id=tenant_id,
            employee_id=emp.id,
            event_type="hired",
            effective_date=join_d,
            details={"employment_type": payload.employment_type},
            recorded_by=actor_user_id,
        )
    )
    if basic > ZERO:
        session.add(
            EmployeeSalaryHistory(
                tenant_id=tenant_id,
                employee_id=emp.id,
                previous_basic=ZERO,
                new_basic=basic,
                effective_date=join_d,
                reason="Initial salary",
            )
        )
    # Seed default annual leave balances for any existing active leave types
    cur_year = join_d.year
    for lt in session.execute(
        select(LeaveType).where(LeaveType.tenant_id == tenant_id, LeaveType.is_active.is_(True))
    ).scalars():
        session.add(
            LeaveBalance(
                tenant_id=tenant_id,
                employee_id=emp.id,
                leave_type_id=lt.id,
                year=cur_year,
                allocated_days=lt.annual_days,
                used_days=Decimal("0.00"),
                remaining_days=lt.annual_days,
            )
        )
    log_hr_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="employee.created",
        resource_type="employee",
        resource_id=str(emp.id),
        details={"employee_code": emp.employee_code},
    )
    return emp


def create_employee(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: EmployeeCreate
) -> Employee:
    emp = create_employee_internal(
        session, tenant_id=tenant_id, actor_user_id=actor_user_id, payload=payload
    )
    session.flush()
    session.refresh(emp)
    session.commit()
    return emp


def list_employees(session: Session, tenant_id: uuid.UUID) -> list[Employee]:
    return list(
        session.execute(
            select(Employee)
            .where(Employee.tenant_id == tenant_id)
            .order_by(Employee.employee_code.asc())
        )
        .scalars()
        .all()
    )


def get_employee_for_user(
    session: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> Employee:
    emp = session.execute(
        select(Employee).where(Employee.tenant_id == tenant_id, Employee.user_id == user_id)
    ).scalar_one_or_none()
    if emp is None:
        raise AppError(
            code="EMPLOYEE_PROFILE_NOT_LINKED",
            message="No employee record is linked to your user account.",
            status_code=404,
        )
    return emp


def upload_employee_document(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    employee_id: uuid.UUID,
    document_type: str,
    raw_bytes: bytes,
    raw_filename: str | None,
    expiry_date: date | None = None,
    storage: ObjectStorageBackend | None = None,
) -> EmployeeDocument:
    emp = session.get(Employee, employee_id)
    if emp is None or emp.tenant_id != tenant_id:
        raise AppError(code="EMPLOYEE_NOT_FOUND", message="Employee not found.", status_code=404)
    sanitized = validate_and_sanitize_document(raw_bytes=raw_bytes, raw_filename=raw_filename)
    key = f"tenants/{tenant_id}/hr/employees/{emp.id}/{uuid.uuid4()}.{sanitized.extension}"
    (storage or get_object_storage()).put_object(
        key=key, data=sanitized.data, content_type=sanitized.mime_type
    )
    doc = EmployeeDocument(
        tenant_id=tenant_id,
        employee_id=emp.id,
        document_type=document_type,
        original_filename=sanitized.original_filename,
        storage_key=key,
        mime_type=sanitized.mime_type,
        file_size=len(sanitized.data),
        expiry_date=expiry_date,
        uploaded_by=actor_user_id,
    )
    session.add(doc)
    session.flush()
    log_hr_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="employee_document.uploaded",
        resource_type="employee_document",
        resource_id=str(doc.id),
    )
    session.flush()
    session.refresh(doc)
    session.commit()
    return doc


# ---------------------------------------------------------------------------
# 8B: Shifts & Attendance
# ---------------------------------------------------------------------------


def create_shift(session: Session, *, tenant_id: uuid.UUID, payload: ShiftCreate) -> EmployeeShift:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(EmployeeShift.id).where(
            EmployeeShift.tenant_id == tenant_id, EmployeeShift.code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="SHIFT_EXISTS", message="Shift code exists.", status_code=409)
    sh = EmployeeShift(
        tenant_id=tenant_id,
        code=code,
        name=payload.name.strip(),
        start_time=payload.start_time,
        end_time=payload.end_time,
        is_overnight=payload.is_overnight,
        grace_minutes=payload.grace_minutes,
        break_minutes=payload.break_minutes,
        standard_hours=payload.standard_hours,
    )
    session.add(sh)
    session.flush()
    session.refresh(sh)
    session.commit()
    return sh


def record_hr_attendance(
    session: Session, *, tenant_id: uuid.UUID, payload: AttendanceLogCreate
) -> HrAttendanceRecord:
    emp = session.get(Employee, payload.employee_id)
    if emp is None or emp.tenant_id != tenant_id:
        raise AppError(code="EMPLOYEE_NOT_FOUND", message="Employee not found.", status_code=404)

    worked = overtime = Decimal("0.00")
    late_mins = early_mins = 0
    att_status = payload.status or "present"

    if payload.check_in_at and payload.check_out_at:
        if payload.shift_id is not None:
            sh = session.get(EmployeeShift, payload.shift_id)
            if sh is not None and sh.tenant_id == tenant_id:
                worked, overtime, late_mins, early_mins, auto_stat = (
                    compute_shift_attendance_metrics(
                        attendance_date=payload.attendance_date,
                        check_in_at=payload.check_in_at,
                        check_out_at=payload.check_out_at,
                        shift_start=sh.start_time,
                        shift_end=sh.end_time,
                        is_overnight=sh.is_overnight,
                        grace_minutes=sh.grace_minutes,
                        break_minutes=sh.break_minutes,
                        standard_hours=sh.standard_hours,
                    )
                )
                if payload.status is None:
                    att_status = auto_stat
        else:
            delta_hrs = Decimal(
                max(0, (payload.check_out_at - payload.check_in_at).total_seconds())
            ) / Decimal("3600")
            worked = delta_hrs.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    existing = session.execute(
        select(HrAttendanceRecord).where(
            HrAttendanceRecord.tenant_id == tenant_id,
            HrAttendanceRecord.employee_id == emp.id,
            HrAttendanceRecord.attendance_date == payload.attendance_date,
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.check_in_at = payload.check_in_at or existing.check_in_at
        existing.check_out_at = payload.check_out_at or existing.check_out_at
        existing.worked_hours = worked
        existing.overtime_hours = overtime
        existing.late_minutes = late_mins
        existing.early_leave_minutes = early_mins
        existing.status = att_status
        existing.notes = payload.notes
        rec = existing
    else:
        rec = HrAttendanceRecord(
            tenant_id=tenant_id,
            employee_id=emp.id,
            shift_id=payload.shift_id,
            attendance_date=payload.attendance_date,
            check_in_at=payload.check_in_at,
            check_out_at=payload.check_out_at,
            worked_hours=worked,
            overtime_hours=overtime,
            late_minutes=late_mins,
            early_leave_minutes=early_mins,
            status=att_status,
            notes=payload.notes,
        )
        session.add(rec)
    session.flush()
    session.refresh(rec)
    session.commit()
    return rec


# ---------------------------------------------------------------------------
# 8C: Leave Management & Approvals
# ---------------------------------------------------------------------------


def create_leave_type(
    session: Session, *, tenant_id: uuid.UUID, payload: LeaveTypeCreate
) -> LeaveType:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(LeaveType.id).where(LeaveType.tenant_id == tenant_id, LeaveType.code == code)
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="LEAVE_TYPE_EXISTS", message="Leave type code exists.", status_code=409)
    lt = LeaveType(
        tenant_id=tenant_id,
        code=code,
        name=payload.name.strip(),
        is_paid=payload.is_paid,
        annual_days=payload.annual_days,
        requires_document=payload.requires_document,
    )
    session.add(lt)
    session.flush()
    session.refresh(lt)
    session.commit()
    return lt


def apply_leave(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    employee_id: uuid.UUID,
    payload: LeaveApplyRequest,
) -> LeaveApplication:
    lt = session.get(LeaveType, payload.leave_type_id)
    if lt is None or lt.tenant_id != tenant_id:
        raise AppError(
            code="LEAVE_TYPE_NOT_FOUND", message="Leave type not found.", status_code=404
        )
    try:
        total_days = count_leave_days(payload.start_date, payload.end_date)
    except ValueError as exc:
        raise AppError(code="INVALID_LEAVE_DATES", message=str(exc), status_code=400) from exc

    year = payload.start_date.year
    bal = session.execute(
        select(LeaveBalance).where(
            LeaveBalance.tenant_id == tenant_id,
            LeaveBalance.employee_id == employee_id,
            LeaveBalance.leave_type_id == lt.id,
            LeaveBalance.year == year,
        )
    ).scalar_one_or_none()
    if bal is None:
        bal = LeaveBalance(
            tenant_id=tenant_id,
            employee_id=employee_id,
            leave_type_id=lt.id,
            year=year,
            allocated_days=lt.annual_days,
            used_days=Decimal("0.00"),
            remaining_days=lt.annual_days,
        )
        session.add(bal)
        session.flush()
    if lt.is_paid and total_days > bal.remaining_days:
        raise AppError(
            code="INSUFFICIENT_LEAVE_BALANCE",
            message=(
                f"Requested {total_days} days exceeds remaining balance ({bal.remaining_days})."
            ),
            status_code=409,
        )

    app_row = LeaveApplication(
        tenant_id=tenant_id,
        employee_id=employee_id,
        leave_type_id=lt.id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        total_days=total_days,
        reason=payload.reason.strip(),
        status="pending",
    )
    session.add(app_row)
    session.flush()
    log_hr_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="leave.applied",
        resource_type="leave_application",
        resource_id=str(app_row.id),
    )
    session.flush()
    session.refresh(app_row)
    session.commit()
    return app_row


def decide_leave(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    approver_user_id: uuid.UUID,
    application_id: uuid.UUID,
    payload: LeaveDecisionRequest,
) -> LeaveApplication:
    app_row = session.execute(
        select(LeaveApplication)
        .where(LeaveApplication.id == application_id, LeaveApplication.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if app_row is None:
        raise AppError(
            code="LEAVE_NOT_FOUND", message="Leave application not found.", status_code=404
        )
    if app_row.status != "pending":
        raise AppError(
            code="LEAVE_ALREADY_DECIDED",
            message=f"Leave is already '{app_row.status}'.",
            status_code=409,
        )

    app_row.status = payload.decision
    session.add(
        LeaveApproval(
            tenant_id=tenant_id,
            leave_application_id=app_row.id,
            approver_user_id=approver_user_id,
            decision=payload.decision,
            comments=payload.comments,
        )
    )
    if payload.decision == "approved":
        bal = session.execute(
            select(LeaveBalance)
            .where(
                LeaveBalance.tenant_id == tenant_id,
                LeaveBalance.employee_id == app_row.employee_id,
                LeaveBalance.leave_type_id == app_row.leave_type_id,
                LeaveBalance.year == app_row.start_date.year,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if bal is not None:
            bal.used_days = (bal.used_days + app_row.total_days).quantize(Decimal("0.01"))
            bal.remaining_days = max(
                Decimal("0.00"), (bal.allocated_days - bal.used_days).quantize(Decimal("0.01"))
            )
        # Auto-mark attendance records as on_leave for approved dates
        cur = app_row.start_date
        while cur <= app_row.end_date:
            att = session.execute(
                select(HrAttendanceRecord).where(
                    HrAttendanceRecord.tenant_id == tenant_id,
                    HrAttendanceRecord.employee_id == app_row.employee_id,
                    HrAttendanceRecord.attendance_date == cur,
                )
            ).scalar_one_or_none()
            if att is None:
                session.add(
                    HrAttendanceRecord(
                        tenant_id=tenant_id,
                        employee_id=app_row.employee_id,
                        attendance_date=cur,
                        status="on_leave",
                        source="leave_auto",
                    )
                )
            else:
                att.status = "on_leave"
            cur += timedelta(days=1)

    emp = session.get(Employee, app_row.employee_id)
    if emp is not None:
        notify_user(
            session,
            tenant_id=tenant_id,
            recipient_user_id=emp.user_id,
            event_type=f"leave.{payload.decision}",
            title=f"Leave request {payload.decision}",
            message=(
                f"Your leave from {app_row.start_date} to {app_row.end_date} "
                f"was {payload.decision}."
            ),
        )
    session.flush()
    session.refresh(app_row)
    session.commit()
    return app_row


# ---------------------------------------------------------------------------
# 8F: Recruitment (no duplicate employee conversion) & Performance
# ---------------------------------------------------------------------------


def convert_candidate_to_employee(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    application_id: uuid.UUID,
    basic_salary: Decimal,
) -> Employee:
    app_row = session.execute(
        select(JobApplication)
        .where(JobApplication.id == application_id, JobApplication.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if app_row is None:
        raise AppError(
            code="APPLICATION_NOT_FOUND", message="Job application not found.", status_code=404
        )
    if app_row.converted_employee_id is not None:
        existing = session.get(Employee, app_row.converted_employee_id)
        if existing is not None:
            return existing
    pos = session.get(JobPosition, app_row.position_id)
    emp = create_employee_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=EmployeeCreate(
            full_name=app_row.candidate_name,
            work_email=app_row.candidate_email,
            phone=app_row.phone,
            department_id=pos.department_id if pos else None,
            basic_salary=basic_salary,
        ),
    )
    app_row.status = "hired"
    app_row.converted_employee_id = emp.id
    session.add(
        OnboardingTask(
            tenant_id=tenant_id, employee_id=emp.id, title="Collect identity documents & contract"
        )
    )
    session.flush()
    session.refresh(emp)
    session.commit()
    return emp


def get_hr_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    total_emp = int(
        session.execute(
            select(func.count(Employee.id)).where(Employee.tenant_id == tenant_id)
        ).scalar_one()
    )
    active_emp = int(
        session.execute(
            select(func.count(Employee.id)).where(
                Employee.tenant_id == tenant_id, Employee.status == "active"
            )
        ).scalar_one()
    )
    pending_leave = int(
        session.execute(
            select(func.count(LeaveApplication.id)).where(
                LeaveApplication.tenant_id == tenant_id, LeaveApplication.status == "pending"
            )
        ).scalar_one()
    )
    open_jobs = int(
        session.execute(
            select(func.count(JobPosition.id)).where(
                JobPosition.tenant_id == tenant_id, JobPosition.status == "open"
            )
        ).scalar_one()
    )
    return {
        "total_employees": total_emp,
        "active_employees": active_emp,
        "departments": len(list_departments(session, tenant_id)),
        "pending_leave_requests": pending_leave,
        "open_job_positions": open_jobs,
    }
