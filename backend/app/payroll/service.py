"""Phase 8D: Decimal-safe Payroll Engine, versioned Nepal tax slabs & Phase 6 GL integration.

IMPORTANT: Tax rates and PF/SSF contribution percentages are strictly configurable
per tenant with effective dates. No IRD/SSF government approval is claimed.
"""

from __future__ import annotations

import io
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.accounting.schemas import JournalEntryCreate, JournalLineIn
from app.accounting.service import (
    create_journal_internal,
    get_account_by_code,
    reverse_journal_entry,
)
from app.core.exceptions import AppError
from app.core.money import HUNDRED, ZERO, fmt_money, round_money
from app.core.sequences import next_document_number
from app.hr.models import Employee, EmployeeProfile
from app.hr.service import log_hr_audit, notify_user
from app.payroll.models import (
    EmployeeLoan,
    EmployeePayslip,
    PayrollDeduction,
    PayrollEarning,
    PayrollItem,
    PayrollPeriod,
    PayrollRun,
    PayrollTaxRule,
    SalaryAdvance,
)

TWELVE = Decimal("12")


def calculate_progressive_tax(annual_taxable: Decimal, slabs: list[dict[str, Any]]) -> Decimal:
    """Compute annual progressive tax strictly using Decimal from ordered slab dicts."""
    income = max(ZERO, round_money(annual_taxable))
    if income <= ZERO or not slabs:
        return ZERO
    prev_limit = ZERO
    total_tax = ZERO
    for slab in slabs:
        raw_up_to = slab.get("up_to")
        rate = Decimal(str(slab.get("rate_percent", "0")))
        if raw_up_to is None:
            band = max(ZERO, income - prev_limit)
            total_tax += band * (rate / HUNDRED)
            break
        limit = Decimal(str(raw_up_to))
        if income <= prev_limit:
            break
        band = min(income, limit) - prev_limit
        if band > ZERO:
            total_tax += band * (rate / HUNDRED)
        prev_limit = limit
    return round_money(total_tax)


def compute_monthly_payroll_breakdown(
    *,
    basic_salary: Decimal,
    extra_earnings: Decimal = ZERO,
    tax_rule: PayrollTaxRule | None,
    loan_deduction: Decimal = ZERO,
    advance_deduction: Decimal = ZERO,
) -> dict[str, Decimal]:
    """Pure Decimal payroll calculator returning monthly earnings, statutory deductions & net."""
    basic = round_money(basic_salary)
    gross = round_money(basic + extra_earnings)

    pf_emp = pf_er = ssf_emp = ssf_er = ZERO
    if tax_rule is not None:
        pf_emp = round_money(basic * (tax_rule.pf_employee_percent / HUNDRED))
        pf_er = round_money(basic * (tax_rule.pf_employer_percent / HUNDRED))
        ssf_emp = round_money(basic * (tax_rule.ssf_employee_percent / HUNDRED))
        ssf_er = round_money(basic * (tax_rule.ssf_employer_percent / HUNDRED))

    annual_taxable = round_money(max(ZERO, (gross - pf_emp - ssf_emp) * TWELVE))
    annual_tax = (
        calculate_progressive_tax(annual_taxable, tax_rule.slabs)
        if tax_rule is not None and tax_rule.slabs
        else ZERO
    )
    monthly_tax = round_money(annual_tax / TWELVE)
    loan = round_money(loan_deduction)
    adv = round_money(advance_deduction)
    total_ded = round_money(monthly_tax + pf_emp + ssf_emp + loan + adv)
    net = round_money(max(ZERO, gross - total_ded))

    return {
        "basic_salary": basic,
        "gross_earnings": gross,
        "pf_employee": pf_emp,
        "pf_employer": pf_er,
        "ssf_employee": ssf_emp,
        "ssf_employer": ssf_er,
        "tax_deduction": monthly_tax,
        "loan_deduction": loan,
        "advance_deduction": adv,
        "total_deductions": total_ded,
        "net_salary": net,
    }


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------


class TaxRuleCreate(BaseModel):
    country_iso: str = Field(default="NP", min_length=2, max_length=2)
    fiscal_year: str = Field(..., min_length=2, max_length=40)
    filing_status: str = Field(default="single", pattern="^(single|married)$")
    effective_from: date
    effective_to: date | None = None
    slabs: list[dict[str, Any]] = Field(default_factory=list)
    pf_employee_percent: Decimal = Field(default=Decimal("0"), ge=0, le=50)
    pf_employer_percent: Decimal = Field(default=Decimal("0"), ge=0, le=50)
    ssf_employee_percent: Decimal = Field(default=Decimal("0"), ge=0, le=50)
    ssf_employer_percent: Decimal = Field(default=Decimal("0"), ge=0, le=50)


class PayrollPeriodCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    start_date: date
    end_date: date


class LoanCreate(BaseModel):
    employee_id: uuid.UUID
    principal_amount: Decimal = Field(..., gt=0)
    monthly_installment: Decimal = Field(..., gt=0)
    issued_date: date | None = None


class AdvanceCreate(BaseModel):
    employee_id: uuid.UUID
    amount: Decimal = Field(..., gt=0)
    advance_date: date | None = None


class PayrollRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    period_id: uuid.UUID
    run_number: str
    total_gross: Decimal
    total_deductions: Decimal
    total_employer_contrib: Decimal
    total_net: Decimal
    employee_count: int
    status: str
    journal_entry_id: uuid.UUID | None
    payment_journal_id: uuid.UUID | None
    finalized_at: datetime | None


# ---------------------------------------------------------------------------
# Services
# ---------------------------------------------------------------------------


def create_tax_rule(
    session: Session, *, tenant_id: uuid.UUID, payload: TaxRuleCreate
) -> PayrollTaxRule:
    max_ver = int(
        session.execute(
            select(func.coalesce(func.max(PayrollTaxRule.version), 0)).where(
                PayrollTaxRule.tenant_id == tenant_id,
                PayrollTaxRule.country_iso == payload.country_iso.upper(),
                PayrollTaxRule.filing_status == payload.filing_status,
            )
        ).scalar_one()
    )
    rule = PayrollTaxRule(
        tenant_id=tenant_id,
        country_iso=payload.country_iso.upper(),
        fiscal_year=payload.fiscal_year,
        filing_status=payload.filing_status,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
        slabs=payload.slabs,
        pf_employee_percent=payload.pf_employee_percent,
        pf_employer_percent=payload.pf_employer_percent,
        ssf_employee_percent=payload.ssf_employee_percent,
        ssf_employer_percent=payload.ssf_employer_percent,
        version=max_ver + 1,
    )
    session.add(rule)
    session.flush()
    session.refresh(rule)
    session.commit()
    return rule


def resolve_payroll_tax_rule(
    session: Session, *, tenant_id: uuid.UUID, filing_status: str, as_of: date
) -> PayrollTaxRule | None:
    return (
        session.execute(
            select(PayrollTaxRule)
            .where(
                PayrollTaxRule.tenant_id == tenant_id,
                PayrollTaxRule.filing_status == filing_status,
                PayrollTaxRule.is_active.is_(True),
                PayrollTaxRule.effective_from <= as_of,
                or_(PayrollTaxRule.effective_to.is_(None), PayrollTaxRule.effective_to >= as_of),
            )
            .order_by(PayrollTaxRule.effective_from.desc(), PayrollTaxRule.version.desc())
        )
        .scalars()
        .first()
    )


def create_payroll_period(
    session: Session, *, tenant_id: uuid.UUID, payload: PayrollPeriodCreate
) -> PayrollPeriod:
    if payload.end_date < payload.start_date:
        raise AppError(
            code="INVALID_DATE_RANGE", message="end_date must be >= start_date.", status_code=400
        )
    code = payload.code.strip().upper()
    dup = session.execute(
        select(PayrollPeriod.id).where(
            PayrollPeriod.tenant_id == tenant_id, PayrollPeriod.code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="PERIOD_EXISTS", message="Payroll period code exists.", status_code=409)
    p = PayrollPeriod(
        tenant_id=tenant_id,
        code=code,
        name=payload.name.strip(),
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    session.add(p)
    session.flush()
    session.refresh(p)
    session.commit()
    return p


def create_employee_loan(
    session: Session, *, tenant_id: uuid.UUID, payload: LoanCreate
) -> EmployeeLoan:
    emp = session.get(Employee, payload.employee_id)
    if emp is None or emp.tenant_id != tenant_id:
        raise AppError(code="EMPLOYEE_NOT_FOUND", message="Employee not found.", status_code=404)
    amt = round_money(payload.principal_amount)
    loan = EmployeeLoan(
        tenant_id=tenant_id,
        employee_id=emp.id,
        principal_amount=amt,
        remaining_balance=amt,
        monthly_installment=round_money(payload.monthly_installment),
        issued_date=payload.issued_date or date.today(),
    )
    session.add(loan)
    session.flush()
    session.refresh(loan)
    session.commit()
    return loan


def create_salary_advance(
    session: Session, *, tenant_id: uuid.UUID, payload: AdvanceCreate
) -> SalaryAdvance:
    emp = session.get(Employee, payload.employee_id)
    if emp is None or emp.tenant_id != tenant_id:
        raise AppError(code="EMPLOYEE_NOT_FOUND", message="Employee not found.", status_code=404)
    amt = round_money(payload.amount)
    adv = SalaryAdvance(
        tenant_id=tenant_id,
        employee_id=emp.id,
        amount=amt,
        remaining_balance=amt,
        advance_date=payload.advance_date or date.today(),
    )
    session.add(adv)
    session.flush()
    session.refresh(adv)
    session.commit()
    return adv


def run_payroll_draft(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, period_id: uuid.UUID
) -> PayrollRun:
    period = session.execute(
        select(PayrollPeriod)
        .where(PayrollPeriod.id == period_id, PayrollPeriod.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if period is None:
        raise AppError(
            code="PERIOD_NOT_FOUND", message="Payroll period not found.", status_code=404
        )
    if period.status == "closed":
        raise AppError(
            code="PERIOD_CLOSED", message="Payroll period is already closed.", status_code=409
        )

    # Prevent duplicate non-reversed payroll run for the same period
    dup_run = session.execute(
        select(PayrollRun).where(
            PayrollRun.tenant_id == tenant_id,
            PayrollRun.period_id == period.id,
            PayrollRun.status != "reversed",
        )
    ).scalar_one_or_none()
    if dup_run is not None:
        raise AppError(
            code="DUPLICATE_PAYROLL_RUN",
            message=f"Payroll run '{dup_run.run_number}' already exists for this period.",
            status_code=409,
        )

    emps = list(
        session.execute(
            select(Employee).where(
                Employee.tenant_id == tenant_id, Employee.status.in_(("active", "probation"))
            )
        )
        .scalars()
        .all()
    )
    if not emps:
        raise AppError(
            code="NO_ELIGIBLE_EMPLOYEES", message="No eligible active employees.", status_code=400
        )

    rnum = next_document_number(session, tenant_id=tenant_id, doc_type="payroll_run", prefix="PR")
    run = PayrollRun(tenant_id=tenant_id, period_id=period.id, run_number=rnum, status="draft")
    session.add(run)
    session.flush()

    tot_gross = tot_ded = tot_er = tot_net = ZERO
    for emp in emps:
        prof = session.execute(
            select(EmployeeProfile).where(EmployeeProfile.employee_id == emp.id)
        ).scalar_one_or_none()
        filing = prof.tax_filing_status if prof else "single"
        rule = resolve_payroll_tax_rule(
            session, tenant_id=tenant_id, filing_status=filing, as_of=period.end_date
        )

        loans = (
            session.execute(
                select(EmployeeLoan).where(
                    EmployeeLoan.tenant_id == tenant_id,
                    EmployeeLoan.employee_id == emp.id,
                    EmployeeLoan.status == "active",
                )
            )
            .scalars()
            .all()
        )
        loan_ded = sum((min(ln.monthly_installment, ln.remaining_balance) for ln in loans), ZERO)

        advs = (
            session.execute(
                select(SalaryAdvance).where(
                    SalaryAdvance.tenant_id == tenant_id,
                    SalaryAdvance.employee_id == emp.id,
                    SalaryAdvance.status == "active",
                )
            )
            .scalars()
            .all()
        )
        adv_ded = sum((a.remaining_balance for a in advs), ZERO)

        calc = compute_monthly_payroll_breakdown(
            basic_salary=emp.basic_salary,
            tax_rule=rule,
            loan_deduction=loan_ded,
            advance_deduction=adv_ded,
        )
        item = PayrollItem(
            tenant_id=tenant_id,
            run_id=run.id,
            period_id=period.id,
            employee_id=emp.id,
            basic_salary=calc["basic_salary"],
            gross_earnings=calc["gross_earnings"],
            total_deductions=calc["total_deductions"],
            tax_deduction=calc["tax_deduction"],
            pf_employee=calc["pf_employee"],
            pf_employer=calc["pf_employer"],
            ssf_employee=calc["ssf_employee"],
            ssf_employer=calc["ssf_employer"],
            loan_deduction=calc["loan_deduction"],
            advance_deduction=calc["advance_deduction"],
            net_salary=calc["net_salary"],
        )
        session.add(item)
        session.flush()
        session.add(
            PayrollEarning(
                tenant_id=tenant_id,
                payroll_item_id=item.id,
                code="BASIC",
                name="Basic Salary",
                amount=calc["basic_salary"],
            )
        )
        if calc["tax_deduction"] > ZERO:
            session.add(
                PayrollDeduction(
                    tenant_id=tenant_id,
                    payroll_item_id=item.id,
                    code="TDS",
                    name="Income Tax Deduction",
                    amount=calc["tax_deduction"],
                )
            )
        if calc["pf_employee"] > ZERO:
            session.add(
                PayrollDeduction(
                    tenant_id=tenant_id,
                    payroll_item_id=item.id,
                    code="PF_EMP",
                    name="Provident Fund (Employee)",
                    amount=calc["pf_employee"],
                )
            )
        if calc["ssf_employee"] > ZERO:
            session.add(
                PayrollDeduction(
                    tenant_id=tenant_id,
                    payroll_item_id=item.id,
                    code="SSF_EMP",
                    name="Social Security Fund (Employee)",
                    amount=calc["ssf_employee"],
                )
            )

        tot_gross += calc["gross_earnings"]
        tot_ded += calc["total_deductions"]
        tot_er += round_money(calc["pf_employer"] + calc["ssf_employer"])
        tot_net += calc["net_salary"]

    run.total_gross = round_money(tot_gross)
    run.total_deductions = round_money(tot_ded)
    run.total_employer_contrib = round_money(tot_er)
    run.total_net = round_money(tot_net)
    run.employee_count = len(emps)
    log_hr_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="payroll.run_created",
        resource_type="payroll_run",
        resource_id=str(run.id),
        details={"run_number": run.run_number, "employees": len(emps)},
    )
    session.flush()
    session.refresh(run)
    session.commit()
    return run


def finalize_payroll_run(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, run_id: uuid.UUID
) -> PayrollRun:
    """Finalize payroll, generate immutable payslips & post balanced Phase 6 GL journal."""
    run = session.execute(
        select(PayrollRun)
        .where(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if run is None:
        raise AppError(
            code="PAYROLL_RUN_NOT_FOUND", message="Payroll run not found.", status_code=404
        )
    if run.status == "finalized":
        return run
    if run.status == "reversed":
        raise AppError(
            code="PAYROLL_REVERSED", message="Cannot finalize a reversed run.", status_code=409
        )

    period = session.get(PayrollPeriod, run.period_id)
    assert period is not None
    items = list(
        session.execute(select(PayrollItem).where(PayrollItem.run_id == run.id)).scalars().all()
    )

    total_tax = round_money(sum((i.tax_deduction for i in items), ZERO))
    total_statutory = round_money(
        sum((i.pf_employee + i.pf_employer + i.ssf_employee + i.ssf_employer for i in items), ZERO)
    )
    total_recoveries = round_money(
        sum((i.loan_deduction + i.advance_deduction for i in items), ZERO)
    )
    total_expense = round_money(run.total_gross + run.total_employer_contrib)

    lines: list[JournalLineIn] = [
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "5200").id,
            debit=total_expense,
            description=f"Salaries & employer contrib ({run.run_number})",
        )
    ]
    if total_tax > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "2100").id,
                credit=total_tax,
                description=f"Payroll TDS payable ({run.run_number})",
            )
        )
    payable_acc_id = get_account_by_code(session, tenant_id, "2300").id
    net_plus_stat_and_rec = round_money(run.total_net + total_statutory + total_recoveries)
    if net_plus_stat_and_rec > ZERO:
        lines.append(
            JournalLineIn(
                account_id=payable_acc_id,
                credit=net_plus_stat_and_rec,
                description=f"Salaries, PF/SSF & deductions payable ({run.run_number})",
            )
        )

    je = create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=period.end_date,
            reference_number=run.run_number,
            description=f"Finalized payroll {run.run_number} ({period.name})",
            source_module="payroll",
            source_id=str(run.id),
            idempotency_key=f"payroll-finalize:{run.id}",
            post_immediately=True,
            lines=lines,
        ),
    )
    run.journal_entry_id = je.id
    run.status = "finalized"
    run.approved_by = actor_user_id
    run.finalized_at = datetime.now(tz=UTC)
    period.status = "closed"

    # Generate immutable employee payslips & notify linked users
    for it in items:
        emp = session.get(Employee, it.employee_id)
        if emp is None:
            continue
        pnum = next_document_number(session, tenant_id=tenant_id, doc_type="payslip", prefix="SLP")
        snap = {
            "payslip_number": pnum,
            "run_number": run.run_number,
            "period_name": period.name,
            "employee_code": emp.employee_code,
            "employee_name": emp.full_name,
            "basic_salary": str(it.basic_salary),
            "gross_earnings": str(it.gross_earnings),
            "tax_deduction": str(it.tax_deduction),
            "pf_employee": str(it.pf_employee),
            "ssf_employee": str(it.ssf_employee),
            "loan_deduction": str(it.loan_deduction),
            "advance_deduction": str(it.advance_deduction),
            "total_deductions": str(it.total_deductions),
            "net_salary": str(it.net_salary),
        }
        session.add(
            EmployeePayslip(
                tenant_id=tenant_id,
                payslip_number=pnum,
                run_id=run.id,
                employee_id=emp.id,
                period_name=period.name,
                snapshot=snap,
            )
        )
        notify_user(
            session,
            tenant_id=tenant_id,
            recipient_user_id=emp.user_id,
            event_type="payroll.payslip_issued",
            title=f"Payslip ready: {period.name}",
            message=f"Your payslip {pnum} (Net: {it.net_salary}) is now available.",
        )

    log_hr_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="payroll.finalized",
        resource_type="payroll_run",
        resource_id=str(run.id),
        details={"journal_entry_id": str(je.id), "total_net": str(run.total_net)},
    )
    session.flush()
    session.refresh(run)
    session.commit()
    return run


def reverse_payroll_run(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, run_id: uuid.UUID
) -> PayrollRun:
    run = session.execute(
        select(PayrollRun)
        .where(PayrollRun.id == run_id, PayrollRun.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if run is None:
        raise AppError(
            code="PAYROLL_RUN_NOT_FOUND", message="Payroll run not found.", status_code=404
        )
    if run.status == "reversed":
        return run
    if run.journal_entry_id is not None:
        reverse_journal_entry(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            journal_id=run.journal_entry_id,
            reason=f"Payroll reversal {run.run_number}",
        )
    run.status = "reversed"
    period = session.get(PayrollPeriod, run.period_id)
    if period is not None:
        period.status = "open"
    log_hr_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="payroll.reversed",
        resource_type="payroll_run",
        resource_id=str(run.id),
    )
    session.flush()
    session.refresh(run)
    session.commit()
    return run


def render_payslip_pdf(slip: EmployeePayslip) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
    )
    styles = getSampleStyleSheet()
    s = slip.snapshot
    elems: list[Any] = [
        Paragraph(f"<b>PAYSLIP — {s.get('period_name', slip.period_name)}</b>", styles["Title"]),
        Spacer(1, 4 * mm),
        Paragraph(
            f"<b>Payslip No:</b> {slip.payslip_number} &nbsp;&nbsp; "
            f"<b>Employee:</b> {s.get('employee_name', '')} ({s.get('employee_code', '')})",
            styles["Normal"],
        ),
        Spacer(1, 5 * mm),
    ]
    rows = [
        ["Component", "Amount"],
        ["Basic Salary", fmt_money(Decimal(str(s.get("basic_salary", "0"))))],
        ["Gross Earnings", fmt_money(Decimal(str(s.get("gross_earnings", "0"))))],
        ["Income Tax (TDS)", fmt_money(Decimal(str(s.get("tax_deduction", "0"))))],
        ["PF (Employee)", fmt_money(Decimal(str(s.get("pf_employee", "0"))))],
        ["SSF (Employee)", fmt_money(Decimal(str(s.get("ssf_employee", "0"))))],
        ["Loan Recovery", fmt_money(Decimal(str(s.get("loan_deduction", "0"))))],
        ["Advance Recovery", fmt_money(Decimal(str(s.get("advance_deduction", "0"))))],
        ["Total Deductions", fmt_money(Decimal(str(s.get("total_deductions", "0"))))],
        ["NET SALARY", fmt_money(Decimal(str(s.get("net_salary", "0"))))],
    ]
    tbl = Table(rows, colWidths=[110 * mm, 55 * mm])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F4C5C")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F1F5F9")),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elems.append(tbl)
    elems.append(Spacer(1, 6 * mm))
    elems.append(
        Paragraph(
            "Generated from immutable payroll snapshot. Not a government/IRD-certified filing.",
            styles["Italic"],
        )
    )
    doc.build(elems)
    return buf.getvalue()
