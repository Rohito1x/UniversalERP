"""Sub-phase 7D: Healthcare services with clinical authorization & append-only audit logs.

NOTE: Administrative & clinical documentation foundation only; NO automated
diagnosis or treatment recommendation logic is implemented.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.core.sequences import next_document_number
from app.industries.common import post_simple_gl
from app.industries.healthcare.models import (
    Appointment,
    ClinicalAccessLog,
    ClinicalVisit,
    Doctor,
    LaboratoryRequest,
    LaboratoryResult,
    Patient,
    Prescription,
)


def _audit_clinical(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    patient_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str,
) -> None:
    session.add(
        ClinicalAccessLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            patient_id=patient_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
        )
    )


class PatientCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=160)
    date_of_birth: date | None = None
    gender: str | None = None
    phone: str | None = None
    blood_group: str | None = None


class DoctorCreate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=160)
    license_number: str = Field(..., min_length=1, max_length=64)
    specialty: str = Field(..., min_length=1, max_length=120)
    consultation_fee: Decimal = Field(default=Decimal("0"), ge=0)


class AppointmentCreate(BaseModel):
    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    scheduled_at: datetime
    reason: str | None = None


class ClinicalVisitCreate(BaseModel):
    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    visit_date: date | None = None
    chief_complaint: str = Field(..., min_length=1)
    clinical_notes: str | None = None
    consultation_fee: Decimal | None = Field(default=None, ge=0)


class PrescriptionCreate(BaseModel):
    visit_id: uuid.UUID
    medication_summary: str = Field(..., min_length=1)
    dosage_instructions: str = Field(..., min_length=1)


class LabRequestCreate(BaseModel):
    patient_id: uuid.UUID
    doctor_id: uuid.UUID | None = None
    test_name: str = Field(..., min_length=1, max_length=200)


class LabResultCreate(BaseModel):
    result_summary: str = Field(..., min_length=1)


def register_patient(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: PatientCreate
) -> Patient:
    code = next_document_number(session, tenant_id=tenant_id, doc_type="patient", prefix="PAT")
    pat = Patient(
        tenant_id=tenant_id,
        patient_code=code,
        full_name=payload.full_name.strip(),
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        phone=payload.phone,
        blood_group=payload.blood_group,
    )
    session.add(pat)
    session.flush()
    _audit_clinical(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        patient_id=pat.id,
        action="patient.registered",
        resource_type="patient",
        resource_id=str(pat.id),
    )
    session.flush()
    session.refresh(pat)
    session.commit()
    return pat


def list_patients(session: Session, tenant_id: uuid.UUID) -> list[Patient]:
    return list(
        session.execute(
            select(Patient)
            .where(Patient.tenant_id == tenant_id)
            .order_by(Patient.created_at.desc())
        )
        .scalars()
        .all()
    )


def register_doctor(session: Session, *, tenant_id: uuid.UUID, payload: DoctorCreate) -> Doctor:
    doc = Doctor(
        tenant_id=tenant_id,
        full_name=payload.full_name.strip(),
        license_number=payload.license_number.strip(),
        specialty=payload.specialty.strip(),
        consultation_fee=round_money(payload.consultation_fee),
    )
    session.add(doc)
    session.flush()
    session.refresh(doc)
    session.commit()
    return doc


def list_doctors(session: Session, tenant_id: uuid.UUID) -> list[Doctor]:
    return list(
        session.execute(
            select(Doctor).where(Doctor.tenant_id == tenant_id).order_by(Doctor.full_name)
        )
        .scalars()
        .all()
    )


def create_appointment(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: AppointmentCreate
) -> Appointment:
    pat = session.get(Patient, payload.patient_id)
    doc = session.get(Doctor, payload.doctor_id)
    if pat is None or pat.tenant_id != tenant_id:
        raise AppError(code="PATIENT_NOT_FOUND", message="Patient not found.", status_code=404)
    if doc is None or doc.tenant_id != tenant_id:
        raise AppError(code="DOCTOR_NOT_FOUND", message="Doctor not found.", status_code=404)
    appt = Appointment(
        tenant_id=tenant_id,
        patient_id=pat.id,
        doctor_id=doc.id,
        scheduled_at=payload.scheduled_at,
        reason=payload.reason,
    )
    session.add(appt)
    session.flush()
    _audit_clinical(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        patient_id=pat.id,
        action="appointment.created",
        resource_type="appointment",
        resource_id=str(appt.id),
    )
    session.flush()
    session.refresh(appt)
    session.commit()
    return appt


def record_clinical_visit(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: ClinicalVisitCreate,
) -> ClinicalVisit:
    pat = session.get(Patient, payload.patient_id)
    doc = session.get(Doctor, payload.doctor_id)
    if pat is None or pat.tenant_id != tenant_id:
        raise AppError(code="PATIENT_NOT_FOUND", message="Patient not found.", status_code=404)
    if doc is None or doc.tenant_id != tenant_id:
        raise AppError(code="DOCTOR_NOT_FOUND", message="Doctor not found.", status_code=404)
    fee = round_money(
        payload.consultation_fee if payload.consultation_fee is not None else doc.consultation_fee
    )
    vdate = payload.visit_date or date.today()
    visit = ClinicalVisit(
        tenant_id=tenant_id,
        patient_id=pat.id,
        doctor_id=doc.id,
        visit_date=vdate,
        chief_complaint=payload.chief_complaint,
        clinical_notes=payload.clinical_notes,
        consultation_fee=fee,
        recorded_by=actor_user_id,
    )
    session.add(visit)
    session.flush()
    if fee > ZERO:
        visit.journal_entry_id = post_simple_gl(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            entry_date=vdate,
            reference_number=f"VIS-{str(visit.id)[:8].upper()}",
            description=f"Consultation fee for {pat.patient_code}",
            source_module="healthcare",
            source_id=str(visit.id),
            idempotency_key=f"hc-visit:{visit.id}",
            debit_code="1000",
            credit_code="4010",
            amount=fee,
        )
    _audit_clinical(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        patient_id=pat.id,
        action="clinical_visit.recorded",
        resource_type="clinical_visit",
        resource_id=str(visit.id),
    )
    session.flush()
    session.refresh(visit)
    session.commit()
    return visit


def create_prescription(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: PrescriptionCreate
) -> Prescription:
    visit = session.get(ClinicalVisit, payload.visit_id)
    if visit is None or visit.tenant_id != tenant_id:
        raise AppError(code="VISIT_NOT_FOUND", message="Clinical visit not found.", status_code=404)
    rx = Prescription(
        tenant_id=tenant_id,
        visit_id=visit.id,
        patient_id=visit.patient_id,
        doctor_id=visit.doctor_id,
        medication_summary=payload.medication_summary,
        dosage_instructions=payload.dosage_instructions,
    )
    session.add(rx)
    session.flush()
    _audit_clinical(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        patient_id=visit.patient_id,
        action="prescription.created",
        resource_type="prescription",
        resource_id=str(rx.id),
    )
    session.flush()
    session.refresh(rx)
    session.commit()
    return rx


def create_lab_request(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: LabRequestCreate
) -> LaboratoryRequest:
    pat = session.get(Patient, payload.patient_id)
    if pat is None or pat.tenant_id != tenant_id:
        raise AppError(code="PATIENT_NOT_FOUND", message="Patient not found.", status_code=404)
    req = LaboratoryRequest(
        tenant_id=tenant_id,
        patient_id=pat.id,
        doctor_id=payload.doctor_id,
        test_name=payload.test_name.strip(),
    )
    session.add(req)
    session.flush()
    _audit_clinical(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        patient_id=pat.id,
        action="lab_request.created",
        resource_type="laboratory_request",
        resource_id=str(req.id),
    )
    session.flush()
    session.refresh(req)
    session.commit()
    return req


def record_lab_result(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    lab_request_id: uuid.UUID,
    payload: LabResultCreate,
) -> LaboratoryResult:
    req = session.get(LaboratoryRequest, lab_request_id)
    if req is None or req.tenant_id != tenant_id:
        raise AppError(
            code="LAB_REQUEST_NOT_FOUND", message="Lab request not found.", status_code=404
        )
    res = LaboratoryResult(
        tenant_id=tenant_id,
        lab_request_id=req.id,
        result_summary=payload.result_summary,
        verified_by=actor_user_id,
    )
    req.status = "completed"
    session.add(res)
    session.flush()
    _audit_clinical(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        patient_id=req.patient_id,
        action="lab_result.recorded",
        resource_type="laboratory_result",
        resource_id=str(res.id),
    )
    session.flush()
    session.refresh(res)
    session.commit()
    return res


def get_healthcare_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    return {
        "total_patients": int(
            session.execute(
                select(func.count(Patient.id)).where(Patient.tenant_id == tenant_id)
            ).scalar_one()
        ),
        "total_doctors": int(
            session.execute(
                select(func.count(Doctor.id)).where(Doctor.tenant_id == tenant_id)
            ).scalar_one()
        ),
        "pending_lab_requests": int(
            session.execute(
                select(func.count(LaboratoryRequest.id)).where(
                    LaboratoryRequest.tenant_id == tenant_id,
                    LaboratoryRequest.status == "requested",
                )
            ).scalar_one()
        ),
    }
