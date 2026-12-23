"""Sub-phase 7C: Education services (students, timetable conflicts, exams, fees & parent auth)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.core.sequences import next_document_number
from app.industries.common import post_simple_gl
from app.industries.education.models import (
    AcademicYear,
    AttendanceRecord,
    EduClass,
    EduSubject,
    EduTeacher,
    ExaminationMark,
    ExaminationRecord,
    FeeStructure,
    GradeScale,
    Guardian,
    Student,
    StudentFeePayment,
    StudentGuardian,
    TimetableEntry,
)


class StudentCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=160)
    date_of_birth: date | None = None
    class_id: uuid.UUID | None = None
    address: str | None = None
    guardian_name: str | None = None
    guardian_phone: str | None = None


class StudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    admission_number: str
    full_name: str
    date_of_birth: date | None
    class_id: uuid.UUID | None
    address: str | None
    status: str


class AttendanceCreate(BaseModel):
    student_id: uuid.UUID | None = None
    teacher_id: uuid.UUID | None = None
    attendance_date: date
    status: str = Field(..., pattern="^(present|absent|late|excused)$")
    remarks: str | None = None


class TimetableCreate(BaseModel):
    class_id: uuid.UUID
    subject_id: uuid.UUID
    teacher_id: uuid.UUID
    day_of_week: str = Field(..., min_length=2, max_length=16)
    period_slot: str = Field(..., min_length=1, max_length=32)
    room_code: str = Field(..., min_length=1, max_length=32)


class ExamCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    exam_date: date
    max_marks: Decimal = Field(default=Decimal("100"), gt=0)


class MarkCreate(BaseModel):
    student_id: uuid.UUID
    subject_id: uuid.UUID
    marks_obtained: Decimal = Field(..., ge=0)


class FeeStructureCreate(BaseModel):
    class_id: uuid.UUID | None = None
    fee_type: str = Field(default="tuition", max_length=48)
    name: str = Field(..., min_length=1, max_length=140)
    amount: Decimal = Field(..., gt=0)


class FeePaymentCreate(BaseModel):
    student_id: uuid.UUID
    fee_structure_id: uuid.UUID | None = None
    amount: Decimal = Field(..., gt=0)
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0)
    payment_method: str = Field(default="cash", max_length=40)


def create_academic_year(
    session: Session, *, tenant_id: uuid.UUID, name: str, start_date: date, end_date: date
) -> AcademicYear:
    ay = AcademicYear(
        tenant_id=tenant_id,
        name=name.strip(),
        start_date=start_date,
        end_date=end_date,
        is_current=True,
    )
    session.add(ay)
    session.flush()
    session.refresh(ay)
    session.commit()
    return ay


def create_class(
    session: Session, *, tenant_id: uuid.UUID, name: str, grade_level: int = 1
) -> EduClass:
    c = EduClass(tenant_id=tenant_id, name=name.strip(), grade_level=grade_level)
    session.add(c)
    session.flush()
    session.refresh(c)
    session.commit()
    return c


def create_subject(session: Session, *, tenant_id: uuid.UUID, code: str, name: str) -> EduSubject:
    s = EduSubject(tenant_id=tenant_id, code=code.strip().upper(), name=name.strip())
    session.add(s)
    session.flush()
    session.refresh(s)
    session.commit()
    return s


def create_teacher(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    employee_code: str,
    full_name: str,
    specialization: str | None = None,
) -> EduTeacher:
    t = EduTeacher(
        tenant_id=tenant_id,
        employee_code=employee_code.strip().upper(),
        full_name=full_name.strip(),
        specialization=specialization,
    )
    session.add(t)
    session.flush()
    session.refresh(t)
    session.commit()
    return t


def register_student(session: Session, *, tenant_id: uuid.UUID, payload: StudentCreate) -> Student:
    adm_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="student_adm", prefix="STU"
    )
    stu = Student(
        tenant_id=tenant_id,
        admission_number=adm_num,
        full_name=payload.full_name.strip(),
        date_of_birth=payload.date_of_birth,
        class_id=payload.class_id,
        address=payload.address,
    )
    session.add(stu)
    session.flush()
    if payload.guardian_name:
        g = Guardian(
            tenant_id=tenant_id,
            full_name=payload.guardian_name.strip(),
            phone=payload.guardian_phone,
        )
        session.add(g)
        session.flush()
        session.add(StudentGuardian(tenant_id=tenant_id, student_id=stu.id, guardian_id=g.id))
    session.flush()
    session.refresh(stu)
    session.commit()
    return stu


def list_students(session: Session, tenant_id: uuid.UUID) -> list[Student]:
    return list(
        session.execute(
            select(Student)
            .where(Student.tenant_id == tenant_id)
            .order_by(Student.created_at.desc())
        )
        .scalars()
        .all()
    )


def record_attendance(
    session: Session, *, tenant_id: uuid.UUID, payload: AttendanceCreate
) -> AttendanceRecord:
    att = AttendanceRecord(
        tenant_id=tenant_id,
        student_id=payload.student_id,
        teacher_id=payload.teacher_id,
        attendance_date=payload.attendance_date,
        status=payload.status,
        remarks=payload.remarks,
    )
    session.add(att)
    session.flush()
    session.refresh(att)
    session.commit()
    return att


def create_timetable_entry(
    session: Session, *, tenant_id: uuid.UUID, payload: TimetableCreate
) -> TimetableEntry:
    """Reject scheduling conflicts for the same teacher OR same room on same day+slot."""
    day = payload.day_of_week.strip().lower()
    slot = payload.period_slot.strip().upper()
    room = payload.room_code.strip().upper()
    conflict = session.execute(
        select(TimetableEntry).where(
            TimetableEntry.tenant_id == tenant_id,
            TimetableEntry.day_of_week == day,
            TimetableEntry.period_slot == slot,
            or_(
                TimetableEntry.teacher_id == payload.teacher_id,
                TimetableEntry.room_code == room,
            ),
        )
    ).scalar_one_or_none()
    if conflict is not None:
        raise AppError(
            code="TIMETABLE_CONFLICT",
            message="Teacher or classroom is already booked for this day and period slot.",
            status_code=409,
        )
    entry = TimetableEntry(
        tenant_id=tenant_id,
        class_id=payload.class_id,
        subject_id=payload.subject_id,
        teacher_id=payload.teacher_id,
        day_of_week=day,
        period_slot=slot,
        room_code=room,
    )
    session.add(entry)
    session.flush()
    session.refresh(entry)
    session.commit()
    return entry


def _resolve_grade_label(session: Session, tenant_id: uuid.UUID, pct: Decimal) -> str:
    scales = (
        session.execute(
            select(GradeScale)
            .where(GradeScale.tenant_id == tenant_id)
            .order_by(GradeScale.min_percent.desc())
        )
        .scalars()
        .all()
    )
    for sc in scales:
        if sc.min_percent <= pct <= sc.max_percent:
            return sc.grade_label
    if pct >= Decimal("90"):
        return "A+"
    if pct >= Decimal("80"):
        return "A"
    if pct >= Decimal("70"):
        return "B+"
    if pct >= Decimal("60"):
        return "B"
    if pct >= Decimal("40"):
        return "C"
    return "NG"


def create_exam(
    session: Session, *, tenant_id: uuid.UUID, payload: ExamCreate
) -> ExaminationRecord:
    ex = ExaminationRecord(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        exam_date=payload.exam_date,
        max_marks=round_money(payload.max_marks),
    )
    session.add(ex)
    session.flush()
    session.refresh(ex)
    session.commit()
    return ex


def record_exam_mark(
    session: Session, *, tenant_id: uuid.UUID, exam_id: uuid.UUID, payload: MarkCreate
) -> ExaminationMark:
    ex = session.get(ExaminationRecord, exam_id)
    if ex is None or ex.tenant_id != tenant_id:
        raise AppError(code="EXAM_NOT_FOUND", message="Examination not found.", status_code=404)
    if payload.marks_obtained > ex.max_marks:
        raise AppError(
            code="INVALID_MARKS", message="Marks cannot exceed exam max_marks.", status_code=400
        )
    pct = (payload.marks_obtained / ex.max_marks) * Decimal("100")
    grade = _resolve_grade_label(session, tenant_id, pct)
    mk = ExaminationMark(
        tenant_id=tenant_id,
        exam_id=ex.id,
        student_id=payload.student_id,
        subject_id=payload.subject_id,
        marks_obtained=payload.marks_obtained,
        grade_label=grade,
    )
    session.add(mk)
    session.flush()
    session.refresh(mk)
    session.commit()
    return mk


def create_fee_structure(
    session: Session, *, tenant_id: uuid.UUID, payload: FeeStructureCreate
) -> FeeStructure:
    fs = FeeStructure(
        tenant_id=tenant_id,
        class_id=payload.class_id,
        fee_type=payload.fee_type,
        name=payload.name.strip(),
        amount=round_money(payload.amount),
    )
    session.add(fs)
    session.flush()
    session.refresh(fs)
    session.commit()
    return fs


def collect_student_fee(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: FeePaymentCreate,
) -> StudentFeePayment:
    stu = session.get(Student, payload.student_id)
    if stu is None or stu.tenant_id != tenant_id:
        raise AppError(code="STUDENT_NOT_FOUND", message="Student not found.", status_code=404)
    amt = round_money(payload.amount)
    disc = round_money(payload.discount_amount)
    net = round_money(max(ZERO, amt - disc))
    rcpt = next_document_number(session, tenant_id=tenant_id, doc_type="edu_fee", prefix="FEE")
    cash_code = (
        "1010" if payload.payment_method in ("bank_transfer", "card", "digital_wallet") else "1000"
    )
    je_id = post_simple_gl(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        entry_date=date.today(),
        reference_number=rcpt,
        description=f"School fee receipt {rcpt} ({stu.full_name})",
        source_module="education_fees",
        source_id=str(stu.id),
        idempotency_key=f"edu-fee:{rcpt}",
        debit_code=cash_code,
        credit_code="4010",
        amount=net,
    )
    pay = StudentFeePayment(
        tenant_id=tenant_id,
        receipt_number=rcpt,
        student_id=stu.id,
        fee_structure_id=payload.fee_structure_id,
        amount=amt,
        discount_amount=disc,
        net_paid=net,
        payment_method=payload.payment_method,
        payment_date=date.today(),
        journal_entry_id=je_id,
    )
    session.add(pay)
    session.flush()
    session.refresh(pay)
    session.commit()
    return pay


def assert_student_portal_access(
    session: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID, role: str, student_id: uuid.UUID
) -> Student:
    """Prevent parent/student cross-record IDOR access."""
    stu = session.get(Student, student_id)
    if stu is None or stu.tenant_id != tenant_id:
        raise AppError(code="STUDENT_NOT_FOUND", message="Student not found.", status_code=404)
    if role in ("owner", "admin", "manager"):
        return stu
    if stu.user_id == user_id:
        return stu
    linked = session.execute(
        select(StudentGuardian.id)
        .join(Guardian, Guardian.id == StudentGuardian.guardian_id)
        .where(
            StudentGuardian.tenant_id == tenant_id,
            StudentGuardian.student_id == student_id,
            Guardian.user_id == user_id,
        )
        .limit(1)
    ).scalar_one_or_none()
    if linked is None:
        raise AppError(
            code="FORBIDDEN_STUDENT_RECORD",
            message="You are not authorized to view this student's records.",
            status_code=403,
        )
    return stu


def get_education_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    students_cnt = int(
        session.execute(
            select(func.count(Student.id)).where(Student.tenant_id == tenant_id)
        ).scalar_one()
    )
    fees_total = Decimal(
        str(
            session.execute(
                select(func.coalesce(func.sum(StudentFeePayment.net_paid), 0)).where(
                    StudentFeePayment.tenant_id == tenant_id
                )
            ).scalar_one()
        )
    )
    return {
        "total_students": students_cnt,
        "total_teachers": int(
            session.execute(
                select(func.count(EduTeacher.id)).where(EduTeacher.tenant_id == tenant_id)
            ).scalar_one()
        ),
        "total_fees_collected": str(round_money(fees_total)),
    }
