"""Phase 6 configurable effective-dated tax engine models (Nepal-first, global-ready)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class TaxCategory(Base):
    __tablename__ = "tax_categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_tax_cat_tenant_code"),
        CheckConstraint(
            "tax_treatment IN ('taxable', 'exempt', 'zero_rated')", name="treatment_valid"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    tax_treatment: Mapped[str] = mapped_column(String(24), nullable=False, server_default="taxable")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TaxRate(Base):
    __tablename__ = "tax_rates"
    __table_args__ = (
        CheckConstraint("rate_percent >= 0 AND rate_percent <= 100", name="rate_range"),
        Index("ix_tax_rates_effective", "tenant_id", "category_id", "effective_from"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tax_categories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    country_iso: Mapped[str] = mapped_column(String(2), nullable=False, server_default="NP")
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    rate_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_recoverable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TaxTransaction(Base):
    """Append-only tax transaction snapshot preserving exact applied rate."""

    __tablename__ = "tax_transactions"
    __table_args__ = (
        CheckConstraint(
            "tax_type IN ('sales', 'purchase', 'expense', 'adjustment')", name="tax_type_valid"
        ),
        Index("ix_tax_tx_tenant_date", "tenant_id", "tx_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tax_type: Mapped[str] = mapped_column(String(24), nullable=False)
    source_type: Mapped[str] = mapped_column(String(48), nullable=False)
    source_id: Mapped[str] = mapped_column(String(80), nullable=False)
    tx_date: Mapped[date] = mapped_column(Date, nullable=False)
    tax_category_code: Mapped[str] = mapped_column(String(40), nullable=False)
    rate_percent_snapshot: Mapped[Decimal] = mapped_column(Numeric(7, 4), nullable=False)
    taxable_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    is_recoverable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("journal_entries.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
