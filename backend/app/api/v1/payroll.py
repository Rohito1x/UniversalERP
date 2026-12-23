"""Phase 8D Payroll, Nepal Tax Rules, Loans, Advances & Secure Payslips REST routes."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission, has_erp_permission
from app.core.exceptions import AppError
from app.database.session import get_db
from app.hr.models import Employee
from app.payroll import service as pay_svc
from app.payroll.models import (
    EmployeeLoan,
    EmployeePayslip,
    PayrollPeriod,
    PayrollRun,
    PayrollTaxRule,
)

router = APIRouter(prefix="/payroll", tags=["Payroll"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> tuple[uuid.UUID, str]:
    return authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="payroll",
        permission=perm,
    )


@router.get("/tax-rules")
def get_tax_rules(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "payroll:read")
    rows = (
        db.execute(
            select(PayrollTaxRule)
            .where(PayrollTaxRule.tenant_id == tid)
            .order_by(PayrollTaxRule.effective_from.desc(), PayrollTaxRule.version.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(r.id),
            "country_iso": r.country_iso,
            "fiscal_year": r.fiscal_year,
            "filing_status": r.filing_status,
            "effective_from": r.effective_from.isoformat(),
            "version": r.version,
            "pf_employee_percent": str(r.pf_employee_percent),
            "pf_employer_percent": str(r.pf_employer_percent),
            "ssf_employee_percent": str(r.ssf_employee_percent),
            "ssf_employer_percent": str(r.ssf_employer_percent),
            "slabs": r.slabs,
        }
        for r in rows
    ]


@router.post("/tax-rules", status_code=status.HTTP_201_CREATED)
def post_tax_rule(
    payload: pay_svc.TaxRuleCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "payroll:tax_config")
    r = pay_svc.create_tax_rule(db, tenant_id=tid, payload=payload)
    return {"id": str(r.id), "version": r.version, "fiscal_year": r.fiscal_year}


@router.get("/periods")
def get_periods(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "payroll:read")
    rows = (
        db.execute(
            select(PayrollPeriod)
            .where(PayrollPeriod.tenant_id == tid)
            .order_by(PayrollPeriod.start_date.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(p.id),
            "code": p.code,
            "name": p.name,
            "start_date": p.start_date.isoformat(),
            "end_date": p.end_date.isoformat(),
            "status": p.status,
        }
        for p in rows
    ]


@router.post("/periods", status_code=status.HTTP_201_CREATED)
def post_period(
    payload: pay_svc.PayrollPeriodCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "payroll:process")
    p = pay_svc.create_payroll_period(db, tenant_id=tid, payload=payload)
    return {"id": str(p.id), "code": p.code, "status": p.status}


@router.get("/runs", response_model=list[pay_svc.PayrollRunOut])
def get_runs(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[pay_svc.PayrollRunOut]:
    tid, _ = _auth(db, auth, "payroll:read")
    rows = (
        db.execute(
            select(PayrollRun)
            .where(PayrollRun.tenant_id == tid)
            .order_by(PayrollRun.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [pay_svc.PayrollRunOut.model_validate(r) for r in rows]


@router.post(
    "/periods/{period_id}/run",
    response_model=pay_svc.PayrollRunOut,
    status_code=status.HTTP_201_CREATED,
)
def post_run_payroll(
    period_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> pay_svc.PayrollRunOut:
    tid, _ = _auth(db, auth, "payroll:process")
    return pay_svc.PayrollRunOut.model_validate(
        pay_svc.run_payroll_draft(
            db, tenant_id=tid, actor_user_id=auth.user.id, period_id=period_id
        )
    )


@router.post("/runs/{run_id}/finalize", response_model=pay_svc.PayrollRunOut)
def post_finalize_run(
    run_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> pay_svc.PayrollRunOut:
    tid, _ = _auth(db, auth, "payroll:approve")
    return pay_svc.PayrollRunOut.model_validate(
        pay_svc.finalize_payroll_run(db, tenant_id=tid, actor_user_id=auth.user.id, run_id=run_id)
    )


@router.post("/runs/{run_id}/reverse", response_model=pay_svc.PayrollRunOut)
def post_reverse_run(
    run_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> pay_svc.PayrollRunOut:
    tid, _ = _auth(db, auth, "payroll:reverse")
    return pay_svc.PayrollRunOut.model_validate(
        pay_svc.reverse_payroll_run(db, tenant_id=tid, actor_user_id=auth.user.id, run_id=run_id)
    )


@router.post("/loans", status_code=status.HTTP_201_CREATED)
def post_loan(
    payload: pay_svc.LoanCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "payroll:process")
    ln = pay_svc.create_employee_loan(db, tenant_id=tid, payload=payload)
    return {"id": str(ln.id), "remaining_balance": str(ln.remaining_balance)}


@router.get("/loans")
def get_loans(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "payroll:read")
    rows = db.execute(select(EmployeeLoan).where(EmployeeLoan.tenant_id == tid)).scalars().all()
    return [
        {
            "id": str(ln.id),
            "employee_id": str(ln.employee_id),
            "principal_amount": str(ln.principal_amount),
            "remaining_balance": str(ln.remaining_balance),
            "monthly_installment": str(ln.monthly_installment),
            "status": ln.status,
        }
        for ln in rows
    ]


@router.post("/advances", status_code=status.HTTP_201_CREATED)
def post_advance(
    payload: pay_svc.AdvanceCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "payroll:process")
    adv = pay_svc.create_salary_advance(db, tenant_id=tid, payload=payload)
    return {"id": str(adv.id), "remaining_balance": str(adv.remaining_balance)}


@router.get("/payslips")
def get_payslips(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    """HR/Payroll sees all tenant payslips; employees see strictly their own."""
    tid, role = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="employees",
        permission="hr:self",
    )
    stmt = select(EmployeePayslip).where(EmployeePayslip.tenant_id == tid)
    if not has_erp_permission(role, "payroll:read"):
        emp = db.execute(
            select(Employee).where(Employee.tenant_id == tid, Employee.user_id == auth.user.id)
        ).scalar_one_or_none()
        if emp is None:
            return []
        stmt = stmt.where(EmployeePayslip.employee_id == emp.id)
    rows = db.execute(stmt.order_by(EmployeePayslip.issued_at.desc())).scalars().all()
    return [
        {
            "id": str(s.id),
            "payslip_number": s.payslip_number,
            "period_name": s.period_name,
            "net_salary": s.snapshot.get("net_salary", "0"),
            "employee_name": s.snapshot.get("employee_name", ""),
        }
        for s in rows
    ]


@router.get("/payslips/{payslip_id}/pdf")
def get_payslip_pdf(
    payslip_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid, role = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="employees",
        permission="hr:self",
    )
    slip = db.get(EmployeePayslip, payslip_id)
    if slip is None or slip.tenant_id != tid:
        raise AppError(code="PAYSLIP_NOT_FOUND", message="Payslip not found.", status_code=404)
    if not has_erp_permission(role, "payroll:read"):
        emp = db.get(Employee, slip.employee_id)
        if emp is None or emp.user_id != auth.user.id:
            raise AppError(
                code="FORBIDDEN_PAYSLIP",
                message="You are only authorized to access your own payslips.",
                status_code=403,
            )
    pdf = pay_svc.render_payslip_pdf(slip)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{slip.payslip_number}.pdf"'},
    )
