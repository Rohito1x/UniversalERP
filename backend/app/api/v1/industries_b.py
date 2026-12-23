"""Phase 7 industry routes: 7C Education, 7D Healthcare, 7E Manufacturing & 7F Construction."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.database.session import get_db
from app.industries.common import authorize_any_module
from app.industries.construction import service as const_svc
from app.industries.education import service as edu_svc
from app.industries.healthcare import service as hc_svc
from app.industries.manufacturing import service as mfg_svc

edu_router = APIRouter(prefix="/education", tags=["Industry: Education"])
hc_router = APIRouter(prefix="/healthcare", tags=["Industry: Healthcare"])
mfg_router = APIRouter(prefix="/manufacturing", tags=["Industry: Manufacturing"])
const_router = APIRouter(prefix="/construction", tags=["Industry: Construction"])

_EDU_MODS = (
    "student_management",
    "admission",
    "teacher_management",
    "education_attendance",
    "timetable",
    "examination",
    "school_fees",
)
_HC_MODS = (
    "patient_management",
    "appointments",
    "doctor_management",
    "medical_records",
    "healthcare_billing",
    "laboratory_management",
)
_MFG_MODS = (
    "raw_materials",
    "bill_of_materials",
    "production_planning",
    "work_orders",
    "quality_control",
    "finished_goods",
)
_CONST_MODS = (
    "construction_projects",
    "site_management",
    "equipment_tracking",
    "contractors",
    "project_expenses",
    "progress_tracking",
)


def _auth(
    db: Session, auth: AuthenticatedContext, mods: tuple[str, ...], perm: str
) -> tuple[uuid.UUID, str]:
    return authorize_any_module(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_keys=mods,
        permission=perm,
    )


# --- 7C Education ---
@edu_router.get("/dashboard")
def edu_dash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:read")
    return edu_svc.get_education_dashboard(db, tid)


@edu_router.get("/students", response_model=list[edu_svc.StudentOut])
def edu_list_students(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[edu_svc.StudentOut]:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:read")
    return [edu_svc.StudentOut.model_validate(s) for s in edu_svc.list_students(db, tid)]


@edu_router.post(
    "/students", response_model=edu_svc.StudentOut, status_code=status.HTTP_201_CREATED
)
def edu_create_student(
    payload: edu_svc.StudentCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> edu_svc.StudentOut:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:write")
    return edu_svc.StudentOut.model_validate(
        edu_svc.register_student(db, tenant_id=tid, payload=payload)
    )


@edu_router.get("/students/{student_id}", response_model=edu_svc.StudentOut)
def edu_get_student(
    student_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> edu_svc.StudentOut:
    tid, role = _auth(db, auth, _EDU_MODS, "education:read")
    return edu_svc.StudentOut.model_validate(
        edu_svc.assert_student_portal_access(
            db, tenant_id=tid, user_id=auth.user.id, role=role, student_id=student_id
        )
    )


@edu_router.post("/classes", status_code=status.HTTP_201_CREATED)
def edu_create_class(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    name: str = Query(...),
    grade_level: int = Query(1),
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:write")
    c = edu_svc.create_class(db, tenant_id=tid, name=name, grade_level=grade_level)
    return {"id": str(c.id), "name": c.name}


@edu_router.post("/subjects", status_code=status.HTTP_201_CREATED)
def edu_create_subject(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    code: str = Query(...),
    name: str = Query(...),
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:write")
    s = edu_svc.create_subject(db, tenant_id=tid, code=code, name=name)
    return {"id": str(s.id), "code": s.code, "name": s.name}


@edu_router.post("/teachers", status_code=status.HTTP_201_CREATED)
def edu_create_teacher(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    employee_code: str = Query(...),
    full_name: str = Query(...),
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:write")
    t = edu_svc.create_teacher(db, tenant_id=tid, employee_code=employee_code, full_name=full_name)
    return {"id": str(t.id), "full_name": t.full_name}


@edu_router.post("/attendance", status_code=status.HTTP_201_CREATED)
def edu_post_attendance(
    payload: edu_svc.AttendanceCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:write")
    a = edu_svc.record_attendance(db, tenant_id=tid, payload=payload)
    return {"id": str(a.id), "status": a.status}


@edu_router.post("/timetable", status_code=status.HTTP_201_CREATED)
def edu_post_timetable(
    payload: edu_svc.TimetableCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:write")
    tt = edu_svc.create_timetable_entry(db, tenant_id=tid, payload=payload)
    return {"id": str(tt.id), "room_code": tt.room_code, "period_slot": tt.period_slot}


@edu_router.post("/exams", status_code=status.HTTP_201_CREATED)
def edu_post_exam(
    payload: edu_svc.ExamCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:write")
    ex = edu_svc.create_exam(db, tenant_id=tid, payload=payload)
    return {"id": str(ex.id), "name": ex.name}


@edu_router.post("/exams/{exam_id}/marks", status_code=status.HTTP_201_CREATED)
def edu_post_mark(
    exam_id: uuid.UUID,
    payload: edu_svc.MarkCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:write")
    mk = edu_svc.record_exam_mark(db, tenant_id=tid, exam_id=exam_id, payload=payload)
    return {
        "id": str(mk.id),
        "marks_obtained": str(mk.marks_obtained),
        "grade_label": mk.grade_label,
    }


@edu_router.post("/fees/collect", status_code=status.HTTP_201_CREATED)
def edu_collect_fee(
    payload: edu_svc.FeePaymentCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _EDU_MODS, "education:fees")
    pay = edu_svc.collect_student_fee(
        db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload
    )
    return {"id": str(pay.id), "receipt_number": pay.receipt_number, "net_paid": str(pay.net_paid)}


# --- 7D Healthcare ---
@hc_router.get("/dashboard")
def hc_dash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _HC_MODS, "healthcare:read")
    return hc_svc.get_healthcare_dashboard(db, tid)


@hc_router.get("/patients")
def hc_list_patients(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, _HC_MODS, "healthcare:read")
    return [
        {
            "id": str(p.id),
            "patient_code": p.patient_code,
            "full_name": p.full_name,
            "blood_group": p.blood_group,
        }
        for p in hc_svc.list_patients(db, tid)
    ]


@hc_router.post("/patients", status_code=status.HTTP_201_CREATED)
def hc_create_patient(
    payload: hc_svc.PatientCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _HC_MODS, "healthcare:write")
    p = hc_svc.register_patient(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(p.id), "patient_code": p.patient_code, "full_name": p.full_name}


@hc_router.get("/doctors")
def hc_list_doctors(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, _HC_MODS, "healthcare:read")
    return [
        {
            "id": str(d.id),
            "full_name": d.full_name,
            "specialty": d.specialty,
            "consultation_fee": str(d.consultation_fee),
        }
        for d in hc_svc.list_doctors(db, tid)
    ]


@hc_router.post("/doctors", status_code=status.HTTP_201_CREATED)
def hc_create_doctor(
    payload: hc_svc.DoctorCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _HC_MODS, "healthcare:write")
    d = hc_svc.register_doctor(db, tenant_id=tid, payload=payload)
    return {"id": str(d.id), "full_name": d.full_name, "specialty": d.specialty}


@hc_router.post("/appointments", status_code=status.HTTP_201_CREATED)
def hc_create_appt(
    payload: hc_svc.AppointmentCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _HC_MODS, "healthcare:write")
    a = hc_svc.create_appointment(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(a.id), "status": a.status}


@hc_router.post("/visits", status_code=status.HTTP_201_CREATED)
def hc_post_visit(
    payload: hc_svc.ClinicalVisitCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _HC_MODS, "healthcare:clinical_read")
    v = hc_svc.record_clinical_visit(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(v.id), "consultation_fee": str(v.consultation_fee)}


@hc_router.post("/prescriptions", status_code=status.HTTP_201_CREATED)
def hc_post_rx(
    payload: hc_svc.PrescriptionCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _HC_MODS, "healthcare:clinical_read")
    rx = hc_svc.create_prescription(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(rx.id), "visit_id": str(rx.visit_id)}


@hc_router.post("/lab-requests", status_code=status.HTTP_201_CREATED)
def hc_post_lab_req(
    payload: hc_svc.LabRequestCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _HC_MODS, "healthcare:lab")
    req = hc_svc.create_lab_request(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(req.id), "status": req.status}


@hc_router.post("/lab-requests/{lab_request_id}/result", status_code=status.HTTP_201_CREATED)
def hc_post_lab_res(
    lab_request_id: uuid.UUID,
    payload: hc_svc.LabResultCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _HC_MODS, "healthcare:lab")
    res = hc_svc.record_lab_result(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        lab_request_id=lab_request_id,
        payload=payload,
    )
    return {"id": str(res.id)}


# --- 7E Manufacturing ---
@mfg_router.get("/dashboard")
def mfg_dash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _MFG_MODS, "manufacturing:read")
    return mfg_svc.get_manufacturing_dashboard(db, tid)


@mfg_router.get("/boms")
def mfg_list_boms(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, _MFG_MODS, "manufacturing:read")
    return [
        {"id": str(b.id), "bom_code": b.bom_code, "name": b.name, "output_qty": str(b.output_qty)}
        for b in mfg_svc.list_boms(db, tid)
    ]


@mfg_router.post("/boms", status_code=status.HTTP_201_CREATED)
def mfg_create_bom(
    payload: mfg_svc.BomCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _MFG_MODS, "manufacturing:write")
    b = mfg_svc.create_bom(db, tenant_id=tid, payload=payload)
    return {"id": str(b.id), "bom_code": b.bom_code}


@mfg_router.get("/work-orders")
def mfg_list_wos(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, _MFG_MODS, "manufacturing:read")
    return [
        {
            "id": str(o.id),
            "order_number": o.order_number,
            "planned_qty": str(o.planned_qty),
            "produced_qty": str(o.produced_qty),
            "status": o.status,
        }
        for o in mfg_svc.list_production_orders(db, tid)
    ]


@mfg_router.post("/work-orders", status_code=status.HTTP_201_CREATED)
def mfg_create_wo(
    payload: mfg_svc.ProductionOrderCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _MFG_MODS, "manufacturing:write")
    o = mfg_svc.create_production_order(db, tenant_id=tid, payload=payload)
    return {"id": str(o.id), "order_number": o.order_number, "status": o.status}


@mfg_router.post("/work-orders/{order_id}/issue")
def mfg_issue(
    order_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _MFG_MODS, "manufacturing:write")
    o = mfg_svc.issue_materials(db, tenant_id=tid, actor_user_id=auth.user.id, order_id=order_id)
    return {
        "id": str(o.id),
        "status": o.status,
        "actual_material_cost": str(o.actual_material_cost),
    }


@mfg_router.post("/work-orders/{order_id}/qc")
def mfg_qc(
    order_id: uuid.UUID,
    payload: mfg_svc.QcInspectionCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _MFG_MODS, "manufacturing:qc")
    qc = mfg_svc.record_qc_inspection(
        db, tenant_id=tid, actor_user_id=auth.user.id, order_id=order_id, payload=payload
    )
    return {"id": str(qc.id), "result": qc.result}


@mfg_router.post("/work-orders/{order_id}/complete")
def mfg_complete(
    order_id: uuid.UUID,
    payload: mfg_svc.CompleteProductionRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _MFG_MODS, "manufacturing:write")
    o = mfg_svc.complete_production(
        db, tenant_id=tid, actor_user_id=auth.user.id, order_id=order_id, payload=payload
    )
    return {"id": str(o.id), "status": o.status, "produced_qty": str(o.produced_qty)}


# --- 7F Construction ---
@const_router.get("/dashboard")
def const_dash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _CONST_MODS, "construction:read")
    return const_svc.get_construction_dashboard(db, tid)


@const_router.get("/projects")
def const_list_projects(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, _CONST_MODS, "construction:read")
    return [
        {
            "id": str(p.id),
            "project_code": p.project_code,
            "name": p.name,
            "budget_amount": str(p.budget_amount),
            "actual_cost": str(p.actual_cost),
            "status": p.status,
        }
        for p in const_svc.list_projects(db, tid)
    ]


@const_router.post("/projects", status_code=status.HTTP_201_CREATED)
def const_create_project(
    payload: const_svc.ProjectCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _CONST_MODS, "construction:write")
    p = const_svc.create_project(db, tenant_id=tid, payload=payload)
    return {"id": str(p.id), "project_code": p.project_code, "name": p.name}


@const_router.post("/projects/{project_id}/sites", status_code=status.HTTP_201_CREATED)
def const_create_site(
    project_id: uuid.UUID,
    payload: const_svc.SiteCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _CONST_MODS, "construction:write")
    s = const_svc.create_site(db, tenant_id=tid, project_id=project_id, payload=payload)
    return {"id": str(s.id), "name": s.name}


@const_router.post("/projects/{project_id}/expenses", status_code=status.HTTP_201_CREATED)
def const_post_expense(
    project_id: uuid.UUID,
    payload: const_svc.ProjectExpenseCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, _CONST_MODS, "construction:write")
    e = const_svc.record_project_expense(
        db, tenant_id=tid, actor_user_id=auth.user.id, project_id=project_id, payload=payload
    )
    return {"id": str(e.id), "amount": str(e.amount)}
