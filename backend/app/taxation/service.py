"""Configurable effective-dated tax engine (Nepal-first, global-ready).

IMPORTANT: No IRD, CBMS, or government API approval is claimed or fabricated.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.business.models import BusinessSettings, BusinessTaxProfile
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.taxation.models import TaxCategory, TaxRate, TaxTransaction


class TaxCategoryCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    tax_treatment: str = Field(default="taxable", pattern="^(taxable|exempt|zero_rated)$")


class TaxCategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    tax_treatment: str
    is_active: bool


class TaxRateCreate(BaseModel):
    category_id: uuid.UUID
    country_iso: str = Field(default="NP", min_length=2, max_length=2)
    label: str = Field(..., min_length=1, max_length=120)
    rate_percent: Decimal = Field(..., ge=0, le=100)
    effective_from: date
    effective_to: date | None = None
    is_recoverable: bool = True


class TaxRateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    category_id: uuid.UUID
    country_iso: str
    label: str
    rate_percent: Decimal
    effective_from: date
    effective_to: date | None
    is_recoverable: bool
    is_active: bool


class TaxConfigUpdateRequest(BaseModel):
    pan_number: str | None = Field(default=None, max_length=64)
    vat_number: str | None = Field(default=None, max_length=64)
    is_vat_registered: bool | None = None
    fiscal_year: str | None = Field(default=None, max_length=40)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    invoice_prefix: str | None = Field(default=None, min_length=1, max_length=24)
    default_tax_inclusive: bool | None = None
    categories: list[TaxCategoryCreate] = Field(default_factory=list)
    rates: list[TaxRateCreate] = Field(default_factory=list)


def ensure_default_nepal_tax_setup(session: Session, tenant_id: uuid.UUID) -> None:
    """Seed editable Nepal-first VAT/Exempt/Zero-rated tax categories if tenant has none."""
    existing = session.execute(
        select(TaxCategory.id).where(TaxCategory.tenant_id == tenant_id).limit(1)
    ).scalar_one_or_none()
    if existing is not None:
        return

    seeds = [
        ("VAT_STD", "Standard VAT (Configurable)", "taxable", Decimal("13.0000"), True),
        ("ZERO_RATED", "Zero-Rated Supply", "zero_rated", Decimal("0.0000"), True),
        ("EXEMPT", "Tax Exempt", "exempt", Decimal("0.0000"), False),
    ]
    for code, name, treatment, rate, recoverable in seeds:
        cat = TaxCategory(
            tenant_id=tenant_id,
            code=code,
            name=name,
            tax_treatment=treatment,
            is_active=True,
        )
        session.add(cat)
        session.flush()
        session.add(
            TaxRate(
                tenant_id=tenant_id,
                category_id=cat.id,
                country_iso="NP",
                label=f"{name} ({rate}%)",
                rate_percent=rate,
                effective_from=date(2020, 1, 1),
                effective_to=None,
                is_recoverable=recoverable,
                is_active=True,
            )
        )
    session.flush()


def resolve_effective_tax_rate(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    category_code: str,
    as_of_date: date,
) -> tuple[Decimal, bool, str]:
    """Return ``(rate_percent, is_recoverable, tax_treatment)`` effective on ``as_of_date``."""
    cat = session.execute(
        select(TaxCategory).where(
            TaxCategory.tenant_id == tenant_id,
            TaxCategory.code == category_code.strip().upper(),
            TaxCategory.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if cat is None:
        return ZERO, False, "exempt"
    if cat.tax_treatment in ("exempt", "zero_rated"):
        return ZERO, cat.tax_treatment == "zero_rated", cat.tax_treatment

    rate = (
        session.execute(
            select(TaxRate)
            .where(
                TaxRate.tenant_id == tenant_id,
                TaxRate.category_id == cat.id,
                TaxRate.is_active.is_(True),
                TaxRate.effective_from <= as_of_date,
                or_(TaxRate.effective_to.is_(None), TaxRate.effective_to >= as_of_date),
            )
            .order_by(TaxRate.effective_from.desc())
        )
        .scalars()
        .first()
    )
    if rate is None:
        return ZERO, False, cat.tax_treatment
    return round_money(rate.rate_percent), bool(rate.is_recoverable), cat.tax_treatment


def record_tax_transaction(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    tax_type: str,
    source_type: str,
    source_id: str,
    tx_date: date,
    tax_category_code: str,
    rate_percent_snapshot: Decimal,
    taxable_amount: Decimal,
    tax_amount: Decimal,
    is_recoverable: bool,
    journal_entry_id: uuid.UUID | None = None,
) -> TaxTransaction:
    tx = TaxTransaction(
        tenant_id=tenant_id,
        tax_type=tax_type,
        source_type=source_type,
        source_id=source_id,
        tx_date=tx_date,
        tax_category_code=tax_category_code,
        rate_percent_snapshot=round_money(rate_percent_snapshot),
        taxable_amount=round_money(taxable_amount),
        tax_amount=round_money(tax_amount),
        is_recoverable=is_recoverable,
        journal_entry_id=journal_entry_id,
    )
    session.add(tx)
    session.flush()
    return tx


def get_tax_configuration(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    ensure_default_nepal_tax_setup(session, tenant_id)
    session.commit()
    profile = session.execute(
        select(BusinessTaxProfile).where(BusinessTaxProfile.tenant_id == tenant_id)
    ).scalar_one_or_none()
    settings = session.execute(
        select(BusinessSettings).where(BusinessSettings.tenant_id == tenant_id)
    ).scalar_one_or_none()
    cats = list(
        session.execute(
            select(TaxCategory)
            .where(TaxCategory.tenant_id == tenant_id)
            .order_by(TaxCategory.code.asc())
        )
        .scalars()
        .all()
    )
    rates = list(
        session.execute(
            select(TaxRate)
            .where(TaxRate.tenant_id == tenant_id)
            .order_by(TaxRate.effective_from.desc())
        )
        .scalars()
        .all()
    )
    return {
        "pan_number": profile.pan_number if profile else None,
        "vat_number": profile.vat_number if profile else None,
        "is_vat_registered": profile.is_vat_registered if profile else False,
        "currency": settings.currency if settings else "NPR",
        "fiscal_year": settings.fiscal_year if settings else "2083/84",
        "invoice_prefix": settings.invoice_prefix if settings else "INV",
        "default_tax_inclusive": bool(
            (settings.default_tax_configuration or {}).get("tax_inclusive", False)
        )
        if settings
        else False,
        "disclaimer": (
            "Configurable tax engine only. Not IRD, CBMS, or government-certified. "
            "Administrators must verify rates against official regulations."
        ),
        "categories": [TaxCategoryOut.model_validate(c).model_dump(mode="json") for c in cats],
        "rates": [TaxRateOut.model_validate(r).model_dump(mode="json") for r in rates],
    }


def update_tax_configuration(
    session: Session, *, tenant_id: uuid.UUID, payload: TaxConfigUpdateRequest
) -> dict[str, Any]:
    ensure_default_nepal_tax_setup(session, tenant_id)
    profile = session.execute(
        select(BusinessTaxProfile).where(BusinessTaxProfile.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if profile is not None:
        if payload.pan_number is not None:
            profile.pan_number = payload.pan_number.strip() or None
        if payload.vat_number is not None:
            profile.vat_number = payload.vat_number.strip() or None
        if payload.is_vat_registered is not None:
            profile.is_vat_registered = payload.is_vat_registered

    settings = session.execute(
        select(BusinessSettings).where(BusinessSettings.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if settings is not None:
        if payload.fiscal_year is not None:
            settings.fiscal_year = payload.fiscal_year.strip()
        if payload.currency is not None:
            settings.currency = payload.currency.upper()
        if payload.invoice_prefix is not None:
            settings.invoice_prefix = payload.invoice_prefix.strip().upper()
        if payload.default_tax_inclusive is not None:
            cfg = dict(settings.default_tax_configuration or {})
            cfg["tax_inclusive"] = payload.default_tax_inclusive
            settings.default_tax_configuration = cfg

    for c_in in payload.categories:
        code = c_in.code.strip().upper()
        exists = session.execute(
            select(TaxCategory.id).where(
                TaxCategory.tenant_id == tenant_id, TaxCategory.code == code
            )
        ).scalar_one_or_none()
        if exists is None:
            session.add(
                TaxCategory(
                    tenant_id=tenant_id,
                    code=code,
                    name=c_in.name.strip(),
                    tax_treatment=c_in.tax_treatment,
                    is_active=True,
                )
            )
    session.flush()

    for r_in in payload.rates:
        cat = session.get(TaxCategory, r_in.category_id)
        if cat is None or cat.tenant_id != tenant_id:
            raise AppError(
                code="TAX_CATEGORY_NOT_FOUND", message="Tax category not found.", status_code=404
            )
        session.add(
            TaxRate(
                tenant_id=tenant_id,
                category_id=cat.id,
                country_iso=r_in.country_iso.upper(),
                label=r_in.label.strip(),
                rate_percent=round_money(r_in.rate_percent),
                effective_from=r_in.effective_from,
                effective_to=r_in.effective_to,
                is_recoverable=r_in.is_recoverable,
                is_active=True,
            )
        )
    session.commit()
    return get_tax_configuration(session, tenant_id)


def get_tax_reports(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    stmt = select(
        TaxTransaction.tax_type,
        TaxTransaction.tax_category_code,
        TaxTransaction.is_recoverable,
        func.coalesce(func.sum(TaxTransaction.taxable_amount), 0),
        func.coalesce(func.sum(TaxTransaction.tax_amount), 0),
        func.count(TaxTransaction.id),
    ).where(TaxTransaction.tenant_id == tenant_id)
    if date_from:
        stmt = stmt.where(TaxTransaction.tx_date >= date_from)
    if date_to:
        stmt = stmt.where(TaxTransaction.tx_date <= date_to)
    rows = session.execute(
        stmt.group_by(
            TaxTransaction.tax_type,
            TaxTransaction.tax_category_code,
            TaxTransaction.is_recoverable,
        )
    ).all()

    sales_tax = ZERO
    purchase_input_tax = ZERO
    expense_input_tax = ZERO
    adjustment_tax = ZERO
    breakdown: list[dict[str, Any]] = []

    for tx_type, cat_code, recoverable, taxable_raw, tax_raw, cnt in rows:
        taxable = round_money(Decimal(str(taxable_raw)))
        tax = round_money(Decimal(str(tax_raw)))
        if tx_type == "sales":
            sales_tax += tax
        elif tx_type == "purchase" and recoverable:
            purchase_input_tax += tax
        elif tx_type == "expense" and recoverable:
            expense_input_tax += tax
        elif tx_type == "adjustment":
            adjustment_tax += tax
        breakdown.append(
            {
                "tax_type": tx_type,
                "category_code": cat_code,
                "is_recoverable": bool(recoverable),
                "taxable_amount": str(taxable),
                "tax_amount": str(tax),
                "transaction_count": int(cnt),
            }
        )

    net_vat_payable = round_money(
        sales_tax - purchase_input_tax - expense_input_tax + adjustment_tax
    )
    return {
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "output_sales_tax": str(round_money(sales_tax)),
        "input_purchase_tax": str(round_money(purchase_input_tax)),
        "input_expense_tax": str(round_money(expense_input_tax)),
        "tax_adjustments": str(round_money(adjustment_tax)),
        "net_vat_payable": str(net_vat_payable),
        "breakdown": breakdown,
    }
