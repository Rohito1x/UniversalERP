"""Phase 8 Payroll Engine, Nepal Versioned Tax Rules, Loans, Advances & Payslips models."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class PayrollTaxRule(Base):
    """Versioned, effective-dated country payroll tax slabs & PF/SSF configuration."""

    __tablename__ = "payroll_tax_rules"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    country_iso: Mapped[str] = mapped_column(String(2), nullable=False, server_default="NP")
    fiscal_year: Mapped[str] = mapped_column(String(40), nullable=False)
    filing_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="single")
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Ordered list of {"up_to": "500000" | null, "rate_percent": "1.0"}
    slabs: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default="[]")
    pf_employee_percent: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), nullable=False, server_default="0"
    )
    pf_employer_percent: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), nullable=False, server_default="0"
    )
    ssf_employee_percent: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), nullable=False, server_default="0"
    )
    ssf_employer_percent: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), nullable=False, server_default="0"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PayrollPeriod(Base):
    __tablename__ = "payroll_periods"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_payroll_period_code"),
        CheckConstraint("status IN ('open', 'processing', 'closed')", name="ck_pay_period_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="open")


class SalaryStructure(Base):
    __tablename__ = "salary_structures"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_sal_struct_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class SalaryComponent(Base):
    __tablename__ = "salary_components"
    __table_args__ = (
        CheckConstraint("component_type IN ('earning', 'deduction')", name="ck_sal_comp_type"),
        CheckConstraint("calc_type IN ('fixed', 'percent_of_basic')", name="ck_sal_calc_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    structure_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("salary_structures.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    component_type: Mapped[str] = mapped_column(String(16), nullable=False)
    calc_type: Mapped[str] = mapped_column(String(24), nullable=False, server_default="fixed")
    amount_or_percent: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    is_taxable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class EmployeeSalaryStructure(Base):
    __tablename__ = "employee_salary_structures"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    structure_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("salary_structures.id", ondelete="RESTRICT"), nullable=False
    )
    basic_salary: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class PayrollRun(Base):
    __tablename__ = "payroll_runs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "run_number", name="uq_payroll_run_num"),
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'approved', 'finalized', 'reversed')",
            name="ck_payroll_run_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("payroll_periods.id", ondelete="RESTRICT"), nullable=False
    )
    run_number: Mapped[str] = mapped_column(String(64), nullable=False)
    total_gross: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    total_deductions: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    total_employer_contrib: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    total_net: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    employee_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="draft")
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    payment_journal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PayrollItem(Base):
    __tablename__ = "payroll_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "run_id", "employee_id", name="uq_payroll_item_run_emp"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("payroll_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("payroll_periods.id", ondelete="RESTRICT"), nullable=False
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    basic_salary: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    gross_earnings: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    total_deductions: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    tax_deduction: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    pf_employee: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    pf_employer: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    ssf_employee: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    ssf_employer: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    loan_deduction: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    advance_deduction: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    net_salary: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    is_paid: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class PayrollEarning(Base):
    __tablename__ = "payroll_earnings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    payroll_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("payroll_items.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)


class PayrollDeduction(Base):
    __tablename__ = "payroll_deductions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    payroll_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("payroll_items.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)


class EmployeeLoan(Base):
    __tablename__ = "employee_loans"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    principal_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    remaining_balance: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    monthly_installment: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    issued_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="active")


class SalaryAdvance(Base):
    __tablename__ = "salary_advances"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    remaining_balance: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    advance_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="active")


class EmployeePayslip(Base):
    """Immutable generated payslip snapshot for an employee and finalized payroll run."""

    __tablename__ = "employee_payslips"
    __table_args__ = (UniqueConstraint("tenant_id", "payslip_number", name="uq_payslip_num"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    payslip_number: Mapped[str] = mapped_column(String(64), nullable=False)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("payroll_runs.id", ondelete="RESTRICT"), nullable=False
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False
    )
    period_name: Mapped[str] = mapped_column(String(120), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
