"""Phase 6 double-entry accounting, AR/AP, banking, reconciliation & fixed asset models."""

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
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class AccountGroup(Base):
    __tablename__ = "account_groups"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_acc_groups_tenant_code"),
        CheckConstraint(
            "account_type IN ('asset', 'liability', 'equity', 'revenue', 'expense')",
            name="account_type_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_type: Mapped[str] = mapped_column(String(24), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("account_groups.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ChartOfAccount(Base):
    __tablename__ = "chart_of_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_coa_tenant_code"),
        CheckConstraint(
            "account_type IN ('asset', 'liability', 'equity', 'revenue', 'expense')",
            name="account_type_valid",
        ),
        CheckConstraint("normal_balance IN ('debit', 'credit')", name="normal_balance_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    account_type: Mapped[str] = mapped_column(String(24), nullable=False)
    normal_balance: Mapped[str] = mapped_column(String(12), nullable=False)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("account_groups.id", ondelete="SET NULL"), nullable=True
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("chart_of_accounts.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    opening_balance: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    is_control_account: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class FiscalYear(Base):
    __tablename__ = "fiscal_years"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_fiscal_years_tenant_name"),
        CheckConstraint("status IN ('open', 'closed', 'locked')", name="status_valid"),
        CheckConstraint("end_date >= start_date", name="date_range_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="open")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AccountingPeriod(Base):
    __tablename__ = "accounting_periods"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "fiscal_year_id", "period_number", name="uq_acc_period_fy_num"
        ),
        CheckConstraint("status IN ('open', 'closed', 'locked')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fiscal_year_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("fiscal_years.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_number: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="open")


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint("tenant_id", "journal_number", name="uq_journal_tenant_num"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_journal_tenant_idem"),
        CheckConstraint("status IN ('draft', 'posted', 'reversed')", name="status_valid"),
        Index("ix_journal_tenant_date", "tenant_id", "entry_date"),
        Index("ix_journal_tenant_source", "tenant_id", "source_module", "source_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    journal_number: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    fiscal_year_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("fiscal_years.id", ondelete="RESTRICT"), nullable=True
    )
    period_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("accounting_periods.id", ondelete="RESTRICT"), nullable=True
    )
    reference_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    description: Mapped[str] = mapped_column(String(400), nullable=False)
    source_module: Mapped[str] = mapped_column(String(48), nullable=False, server_default="manual")
    source_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    total_debit: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    total_credit: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="draft")
    reversal_of_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reversed_by_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    is_recurring: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    recurring_frequency: Mapped[str | None] = mapped_column(String(24), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint("debit >= 0 AND credit >= 0", name="non_negative"),
        CheckConstraint("NOT (debit > 0 AND credit > 0)", name="single_side_only"),
        CheckConstraint("debit > 0 OR credit > 0", name="non_zero_line"),
        Index("ix_journal_lines_tenant_acc", "tenant_id", "account_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    journal_entry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    debit: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    credit: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("suppliers.id", ondelete="SET NULL"), nullable=True
    )
    cost_centre: Mapped[str | None] = mapped_column(String(64), nullable=True)


class AccountBalance(Base):
    __tablename__ = "account_balances"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "account_id",
            "fiscal_year_id",
            "period_id",
            name="uq_account_balance_key",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    fiscal_year_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("fiscal_years.id", ondelete="RESTRICT"), nullable=True
    )
    period_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("accounting_periods.id", ondelete="RESTRICT"), nullable=True
    )
    debit_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    credit_total: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    closing_balance: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AccountingAuditLog(Base):
    __tablename__ = "accounting_audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(48), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(80), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FinancialClosingRecord(Base):
    __tablename__ = "financial_closing_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fiscal_year_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("fiscal_years.id", ondelete="RESTRICT"), nullable=False
    )
    closing_journal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="RESTRICT"), nullable=True
    )
    net_income: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    closed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    closed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ---------------------------------------------------------------------------
# Banking & Cash Management
# ---------------------------------------------------------------------------


class BankAccount(Base):
    __tablename__ = "bank_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "account_code", name="uq_bank_acc_tenant_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    bank_name: Mapped[str] = mapped_column(String(160), nullable=False)
    account_name: Mapped[str] = mapped_column(String(160), nullable=False)
    account_number_masked: Mapped[str | None] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="NPR")
    coa_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=True
    )
    opening_balance: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    current_balance: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CashAccount(Base):
    __tablename__ = "cash_accounts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "account_code", name="uq_cash_acc_tenant_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="NPR")
    coa_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"), nullable=True
    )
    opening_balance: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    current_balance: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class BankReconciliation(Base):
    __tablename__ = "bank_reconciliations"
    __table_args__ = (
        CheckConstraint("status IN ('in_progress', 'completed')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    bank_account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bank_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    statement_date: Mapped[date] = mapped_column(Date, nullable=False)
    statement_ending_balance: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    book_balance: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    difference: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    matched_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    unmatched_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="in_progress")
    completed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BankTransaction(Base):
    __tablename__ = "bank_transactions"
    __table_args__ = (
        CheckConstraint(
            "tx_type IN "
            "('deposit', 'withdrawal', 'transfer_in', 'transfer_out', 'statement_import')",
            name="tx_type_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    bank_account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bank_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tx_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    tx_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    is_reconciled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    matched_journal_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    reconciliation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("bank_reconciliations.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ---------------------------------------------------------------------------
# AR / AP Bills & Payments
# ---------------------------------------------------------------------------


class CustomerPayment(Base):
    __tablename__ = "customer_payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "payment_number", name="uq_cust_pay_tenant_num"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_cust_pay_tenant_idem"),
        CheckConstraint("status IN ('posted', 'reversed')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    payment_number: Mapped[str] = mapped_column(String(64), nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    bank_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("bank_accounts.id", ondelete="SET NULL"), nullable=True
    )
    cash_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("cash_accounts.id", ondelete="SET NULL"), nullable=True
    )
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    unallocated_amount: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False, server_default="cash")
    reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="posted")
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SupplierBill(Base):
    __tablename__ = "supplier_bills"
    __table_args__ = (
        UniqueConstraint("tenant_id", "bill_number", name="uq_supp_bills_tenant_num"),
        CheckConstraint(
            "status IN ('draft', 'posted', 'partially_paid', 'paid', 'cancelled')",
            name="status_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    bill_number: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    purchase_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("purchase_documents.id", ondelete="SET NULL"), nullable=True
    )
    bill_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    tax_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    grand_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    balance_due: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="draft")
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SupplierPayment(Base):
    __tablename__ = "supplier_payments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "payment_number", name="uq_supp_pay_tenant_num"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_supp_pay_tenant_idem"),
        CheckConstraint("status IN ('posted', 'reversed')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    payment_number: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    bank_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("bank_accounts.id", ondelete="SET NULL"), nullable=True
    )
    cash_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("cash_accounts.id", ondelete="SET NULL"), nullable=True
    )
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    unallocated_amount: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    payment_method: Mapped[str] = mapped_column(
        String(40), nullable=False, server_default="bank_transfer"
    )
    reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="posted")
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        CheckConstraint("payment_type IN ('customer', 'supplier')", name="payment_type_valid"),
        CheckConstraint(
            "target_type IN "
            "('customer_invoice', 'supplier_bill', 'sales_document', 'purchase_document')",
            name="target_type_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    payment_type: Mapped[str] = mapped_column(String(24), nullable=False)
    payment_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    allocated_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    allocated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ---------------------------------------------------------------------------
# Fixed Assets Foundation
# ---------------------------------------------------------------------------


class AssetCategory(Base):
    __tablename__ = "asset_categories"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_asset_cat_tenant_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    default_useful_life_months: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="60"
    )
    default_method: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="straight_line"
    )
    asset_coa_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("chart_of_accounts.id", ondelete="SET NULL"), nullable=True
    )
    accum_dep_coa_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("chart_of_accounts.id", ondelete="SET NULL"), nullable=True
    )
    dep_exp_coa_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("chart_of_accounts.id", ondelete="SET NULL"), nullable=True
    )


class FixedAsset(Base):
    __tablename__ = "fixed_assets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "asset_code", name="uq_fixed_assets_tenant_code"),
        CheckConstraint(
            "depreciation_method IN ('straight_line', 'declining_balance')",
            name="method_valid",
        ),
        CheckConstraint("status IN ('active', 'disposed')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    asset_code: Mapped[str] = mapped_column(String(48), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("asset_categories.id", ondelete="SET NULL"), nullable=True
    )
    acquisition_date: Mapped[date] = mapped_column(Date, nullable=False)
    acquisition_cost: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    residual_value: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    useful_life_months: Mapped[int] = mapped_column(Integer, nullable=False)
    depreciation_method: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="straight_line"
    )
    accumulated_depreciation: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    book_value: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="active")
    disposal_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    disposal_proceeds: Mapped[Decimal | None] = mapped_column(Numeric(19, 4), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DepreciationEntry(Base):
    __tablename__ = "depreciation_entries"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("fixed_assets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    accumulated_after: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    book_value_after: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
