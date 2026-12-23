"""Phase 6 automated invoicing, credit/debit notes, sequences & templates models."""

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


class InvoiceSequence(Base):
    __tablename__ = "invoice_sequences"
    __table_args__ = (
        UniqueConstraint("tenant_id", "prefix", "fiscal_year", name="uq_inv_seq_tenant_pfx_fy"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    prefix: Mapped[str] = mapped_column(String(24), nullable=False)
    fiscal_year: Mapped[str] = mapped_column(String(40), nullable=False)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class InvoiceTemplate(Base):
    __tablename__ = "invoice_templates"
    __table_args__ = (
        CheckConstraint(
            "paper_size IN ('a4', 'a5', 'thermal_58', 'thermal_80')", name="paper_size_valid"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    paper_size: Mapped[str] = mapped_column(String(24), nullable=False, server_default="a4")
    show_logo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    show_pan_vat: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    show_bank_details: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    footer_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CustomerInvoice(Base):
    __tablename__ = "customer_invoices"
    __table_args__ = (
        UniqueConstraint("tenant_id", "invoice_number", name="uq_cust_inv_tenant_num"),
        CheckConstraint(
            "invoice_type IN ('sales_invoice', 'tax_invoice', 'proforma_invoice')",
            name="invoice_type_valid",
        ),
        CheckConstraint(
            "status IN ('draft', 'issued', 'partially_paid', 'paid', 'cancelled')",
            name="status_valid",
        ),
        Index("ix_cust_inv_tenant_due", "tenant_id", "due_date", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    invoice_number: Mapped[str] = mapped_column(String(64), nullable=False)
    invoice_type: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="tax_invoice"
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    sales_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sales_documents.id", ondelete="SET NULL"), nullable=True
    )
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("invoice_templates.id", ondelete="SET NULL"), nullable=True
    )
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="NPR")
    tax_inclusive: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    discount_total: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    taxable_amount: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    tax_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    grand_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    balance_due: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="draft")
    payment_terms: Mapped[str | None] = mapped_column(String(200), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    share_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    business_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    customer_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CustomerInvoiceItem(Base):
    __tablename__ = "customer_invoice_items"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customer_invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str] = mapped_column(String(250), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(64), nullable=True)
    unit_label: Mapped[str | None] = mapped_column(String(24), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    tax_category_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False, server_default="0")
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    line_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)


class CreditNote(Base):
    __tablename__ = "credit_notes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "note_number", name="uq_credit_notes_tenant_num"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    note_number: Mapped[str] = mapped_column(String(64), nullable=False)
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customer_invoices.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    taxable_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="issued")
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DebitNote(Base):
    __tablename__ = "debit_notes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "note_number", name="uq_debit_notes_tenant_num"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    note_number: Mapped[str] = mapped_column(String(64), nullable=False)
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customer_invoices.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    taxable_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="issued")
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
