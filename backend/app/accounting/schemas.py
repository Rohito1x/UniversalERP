"""Pydantic v2 schemas for Phase 6 accounting, AR/AP, banking, tax, invoicing & fixed assets."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------------------
# Account Groups & Chart of Accounts
# ---------------------------------------------------------------------------


class AccountGroupCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=120)
    account_type: str = Field(..., pattern="^(asset|liability|equity|revenue|expense)$")
    parent_id: uuid.UUID | None = None


class AccountGroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    account_type: str
    parent_id: uuid.UUID | None


class AccountCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=160)
    account_type: str = Field(..., pattern="^(asset|liability|equity|revenue|expense)$")
    normal_balance: str | None = Field(default=None, pattern="^(debit|credit)$")
    group_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=300)
    opening_balance: Decimal = Field(default=Decimal("0"))
    is_control_account: bool = False


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    group_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=300)
    opening_balance: Decimal | None = None
    is_active: bool | None = None


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    account_type: str
    normal_balance: str
    group_id: uuid.UUID | None
    parent_id: uuid.UUID | None
    description: str | None
    opening_balance: Decimal
    is_control_account: bool
    is_system: bool
    is_active: bool
    created_at: datetime


class SeedCoaTemplateRequest(BaseModel):
    template: str = Field(
        default="standard",
        pattern="^(standard|retail|wholesale|manufacturing|restaurant|service)$",
    )


# ---------------------------------------------------------------------------
# Fiscal Years & Accounting Periods
# ---------------------------------------------------------------------------


class FiscalYearCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=64)
    start_date: date
    end_date: date
    is_current: bool = True
    calendar_type: str = Field(default="gregorian", pattern="^(gregorian|nepal_bs)$")
    create_monthly_periods: bool = True


class AccountingPeriodOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    fiscal_year_id: uuid.UUID
    period_number: int
    name: str
    start_date: date
    end_date: date
    status: str


class FiscalYearOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    start_date: date
    end_date: date
    is_current: bool
    status: str
    closed_at: datetime | None
    periods: list[AccountingPeriodOut] = Field(default_factory=list)


class CloseFiscalYearRequest(BaseModel):
    notes: str | None = None
    retained_earnings_account_code: str = "3100"


# ---------------------------------------------------------------------------
# Double-Entry Journals
# ---------------------------------------------------------------------------


class JournalLineIn(BaseModel):
    account_id: uuid.UUID
    debit: Decimal = Field(default=Decimal("0"), ge=0)
    credit: Decimal = Field(default=Decimal("0"), ge=0)
    description: str | None = Field(default=None, max_length=300)
    customer_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None
    cost_centre: str | None = Field(default=None, max_length=64)

    @field_validator("debit", "credit")
    @classmethod
    def _reject_float(cls, v: Decimal) -> Decimal:
        if isinstance(v, float):
            raise ValueError("Use decimal strings, never floats.")
        return v


class JournalEntryCreate(BaseModel):
    entry_date: date | None = None
    reference_number: str | None = Field(default=None, max_length=80)
    description: str = Field(..., min_length=2, max_length=400)
    source_module: str = Field(default="manual", max_length=48)
    source_id: str | None = Field(default=None, max_length=80)
    idempotency_key: str | None = Field(default=None, max_length=160)
    is_recurring: bool = False
    recurring_frequency: str | None = Field(
        default=None, pattern="^(daily|weekly|monthly|quarterly|yearly)$"
    )
    post_immediately: bool = False
    lines: list[JournalLineIn] = Field(..., min_length=2)


class JournalLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    account_id: uuid.UUID
    account_code: str | None = None
    account_name: str | None = None
    debit: Decimal
    credit: Decimal
    description: str | None
    customer_id: uuid.UUID | None
    supplier_id: uuid.UUID | None
    cost_centre: str | None


class JournalEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    journal_number: str
    entry_date: date
    fiscal_year_id: uuid.UUID | None
    period_id: uuid.UUID | None
    reference_number: str | None
    description: str
    source_module: str
    source_id: str | None
    total_debit: Decimal
    total_credit: Decimal
    status: str
    reversal_of_id: uuid.UUID | None
    reversed_by_id: uuid.UUID | None
    is_recurring: bool
    recurring_frequency: str | None
    created_by: uuid.UUID | None
    approved_by: uuid.UUID | None
    posted_at: datetime | None
    created_at: datetime
    lines: list[JournalLineOut] = Field(default_factory=list)


class ReverseJournalRequest(BaseModel):
    entry_date: date | None = None
    reason: str | None = Field(default=None, max_length=300)


# ---------------------------------------------------------------------------
# Banking & Cash
# ---------------------------------------------------------------------------


class BankAccountCreate(BaseModel):
    account_code: str = Field(..., min_length=1, max_length=32)
    bank_name: str = Field(..., min_length=1, max_length=160)
    account_name: str = Field(..., min_length=1, max_length=160)
    account_number_masked: str | None = Field(default=None, max_length=64)
    currency: str = Field(default="NPR", min_length=3, max_length=3)
    coa_account_id: uuid.UUID | None = None
    opening_balance: Decimal = Field(default=Decimal("0"))


class BankAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    account_code: str
    bank_name: str
    account_name: str
    account_number_masked: str | None
    currency: str
    coa_account_id: uuid.UUID | None
    opening_balance: Decimal
    current_balance: Decimal
    is_active: bool
    created_at: datetime


class CashAccountCreate(BaseModel):
    account_code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=120)
    currency: str = Field(default="NPR", min_length=3, max_length=3)
    coa_account_id: uuid.UUID | None = None
    opening_balance: Decimal = Field(default=Decimal("0"))


class CashAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    account_code: str
    name: str
    currency: str
    coa_account_id: uuid.UUID | None
    opening_balance: Decimal
    current_balance: Decimal
    is_active: bool


class BankTransactionCreate(BaseModel):
    tx_date: date | None = None
    description: str = Field(..., min_length=1, max_length=300)
    reference: str | None = Field(default=None, max_length=120)
    tx_type: str = Field(..., pattern="^(deposit|withdrawal)$")
    amount: Decimal = Field(..., gt=0)
    contra_account_id: uuid.UUID | None = None


class BankTransferCreate(BaseModel):
    from_bank_account_id: uuid.UUID
    to_bank_account_id: uuid.UUID
    amount: Decimal = Field(..., gt=0)
    tx_date: date | None = None
    reference: str | None = Field(default=None, max_length=120)
    description: str = Field(default="Inter-bank transfer", max_length=300)


class BankTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    bank_account_id: uuid.UUID
    tx_date: date
    description: str
    reference: str | None
    tx_type: str
    amount: Decimal
    is_reconciled: bool
    matched_journal_id: uuid.UUID | None
    reconciliation_id: uuid.UUID | None
    created_at: datetime


class BankReconciliationCreate(BaseModel):
    bank_account_id: uuid.UUID
    statement_date: date
    statement_ending_balance: Decimal
    statement_lines: list[dict[str, Any]] = Field(default_factory=list)
    csv_content: str | None = None


class BankReconciliationMatchRequest(BaseModel):
    transaction_id: uuid.UUID
    journal_entry_id: uuid.UUID | None = None
    mark_reconciled: bool = True


class BankReconciliationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    bank_account_id: uuid.UUID
    statement_date: date
    statement_ending_balance: Decimal
    book_balance: Decimal
    difference: Decimal
    matched_count: int
    unmatched_count: int
    status: str
    completed_at: datetime | None
    created_at: datetime


# ---------------------------------------------------------------------------
# AR / AP Bills & Payments
# ---------------------------------------------------------------------------


class AllocationIn(BaseModel):
    target_type: str = Field(
        ...,
        pattern="^(customer_invoice|supplier_bill|sales_document|purchase_document)$",
    )
    target_id: uuid.UUID
    amount: Decimal = Field(..., gt=0)


class CustomerPaymentCreate(BaseModel):
    customer_id: uuid.UUID
    bank_account_id: uuid.UUID | None = None
    cash_account_id: uuid.UUID | None = None
    payment_date: date | None = None
    amount: Decimal = Field(..., gt=0)
    payment_method: str = Field(default="cash", max_length=40)
    reference: str | None = Field(default=None, max_length=120)
    idempotency_key: str | None = Field(default=None, max_length=120)
    allow_advance: bool = False
    allocations: list[AllocationIn] = Field(default_factory=list)


class CustomerPaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    payment_number: str
    customer_id: uuid.UUID
    bank_account_id: uuid.UUID | None
    cash_account_id: uuid.UUID | None
    payment_date: date
    amount: Decimal
    unallocated_amount: Decimal
    payment_method: str
    reference: str | None
    status: str
    journal_entry_id: uuid.UUID | None
    created_at: datetime


class SupplierBillCreate(BaseModel):
    supplier_id: uuid.UUID
    purchase_document_id: uuid.UUID | None = None
    bill_date: date | None = None
    due_date: date | None = None
    subtotal: Decimal = Field(..., gt=0)
    tax_total: Decimal = Field(default=Decimal("0"), ge=0)
    post_immediately: bool = True
    expense_account_code: str = "5000"


class SupplierBillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    bill_number: str
    supplier_id: uuid.UUID
    purchase_document_id: uuid.UUID | None
    bill_date: date
    due_date: date | None
    subtotal: Decimal
    tax_total: Decimal
    grand_total: Decimal
    paid_amount: Decimal
    balance_due: Decimal
    status: str
    journal_entry_id: uuid.UUID | None
    created_at: datetime


class SupplierPaymentCreate(BaseModel):
    supplier_id: uuid.UUID
    bank_account_id: uuid.UUID | None = None
    cash_account_id: uuid.UUID | None = None
    payment_date: date | None = None
    amount: Decimal = Field(..., gt=0)
    payment_method: str = Field(default="bank_transfer", max_length=40)
    reference: str | None = Field(default=None, max_length=120)
    idempotency_key: str | None = Field(default=None, max_length=120)
    allow_advance: bool = False
    allocations: list[AllocationIn] = Field(default_factory=list)


class SupplierPaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    payment_number: str
    supplier_id: uuid.UUID
    bank_account_id: uuid.UUID | None
    cash_account_id: uuid.UUID | None
    payment_date: date
    amount: Decimal
    unallocated_amount: Decimal
    payment_method: str
    reference: str | None
    status: str
    journal_entry_id: uuid.UUID | None
    created_at: datetime


# ---------------------------------------------------------------------------
# Fixed Assets
# ---------------------------------------------------------------------------


class AssetCategoryCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=120)
    default_useful_life_months: int = Field(default=60, ge=1, le=600)
    default_method: str = Field(
        default="straight_line", pattern="^(straight_line|declining_balance)$"
    )


class AssetCategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    default_useful_life_months: int
    default_method: str


class FixedAssetCreate(BaseModel):
    asset_code: str = Field(..., min_length=1, max_length=48)
    name: str = Field(..., min_length=1, max_length=200)
    category_id: uuid.UUID | None = None
    acquisition_date: date
    acquisition_cost: Decimal = Field(..., gt=0)
    residual_value: Decimal = Field(default=Decimal("0"), ge=0)
    useful_life_months: int = Field(..., ge=1, le=600)
    depreciation_method: str = Field(
        default="straight_line", pattern="^(straight_line|declining_balance)$"
    )


class FixedAssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    asset_code: str
    name: str
    category_id: uuid.UUID | None
    acquisition_date: date
    acquisition_cost: Decimal
    residual_value: Decimal
    useful_life_months: int
    depreciation_method: str
    accumulated_depreciation: Decimal
    book_value: Decimal
    status: str
    disposal_date: date | None
    disposal_proceeds: Decimal | None
    created_at: datetime


class DepreciationPostRequest(BaseModel):
    period_date: date | None = None
    amount: Decimal | None = Field(default=None, gt=0)


class AssetDisposeRequest(BaseModel):
    disposal_date: date | None = None
    disposal_proceeds: Decimal = Field(default=Decimal("0"), ge=0)
