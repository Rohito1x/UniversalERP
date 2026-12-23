"""Sub-phase 7A: Retail outlets, POS terminals/sessions/transactions, price lists & dealers."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class RetailOutlet(Base):
    __tablename__ = "retail_outlets"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_retail_outlets_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    warehouse_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("warehouses.id", ondelete="SET NULL"), nullable=True
    )
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PosTerminal(Base):
    __tablename__ = "pos_terminals"
    __table_args__ = (UniqueConstraint("tenant_id", "terminal_code", name="uq_pos_term_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    outlet_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("retail_outlets.id", ondelete="SET NULL"), nullable=True
    )
    terminal_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class PosSession(Base):
    __tablename__ = "pos_sessions"
    __table_args__ = (CheckConstraint("status IN ('open', 'closed')", name="ck_pos_sess_status"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    terminal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("pos_terminals.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    cashier_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    opening_cash: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    expected_cash: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    closing_cash: Mapped[Decimal | None] = mapped_column(Numeric(19, 4), nullable=True)
    cash_variance: Mapped[Decimal | None] = mapped_column(Numeric(19, 4), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="open")
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PosTransaction(Base):
    __tablename__ = "pos_transactions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "receipt_number", name="uq_pos_tx_receipt_num"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_pos_tx_idem"),
        CheckConstraint("tx_type IN ('sale', 'refund')", name="ck_pos_tx_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("pos_sessions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    receipt_number: Mapped[str] = mapped_column(String(64), nullable=False)
    sales_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("sales_documents.id", ondelete="SET NULL"), nullable=True
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True
    )
    tx_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="sale")
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False, server_default="cash")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    discount_total: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    tax_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    grand_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    amount_tendered: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    change_due: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class RetailPriceList(Base):
    __tablename__ = "retail_price_lists"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_price_list_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    tier_type: Mapped[str] = mapped_column(String(24), nullable=False, server_default="wholesale")
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class RetailPriceListItem(Base):
    __tablename__ = "retail_price_list_items"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    price_list_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("retail_price_lists.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    min_qty: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="1")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)


class RetailDealer(Base):
    __tablename__ = "retail_dealers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False
    )
    dealer_type: Mapped[str] = mapped_column(String(24), nullable=False, server_default="dealer")
    territory: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sales_rep_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    credit_limit: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
