"""Automated invoicing engine: transaction-safe numbering, snapshots, notes & PDFs."""

from __future__ import annotations

import hashlib
import html
import io
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.accounting.schemas import JournalEntryCreate, JournalLineIn
from app.accounting.service import (
    create_journal_internal,
    get_account_by_code,
    log_accounting_audit,
    reverse_journal_entry,
)
from app.business.models import BusinessLogo, BusinessSettings
from app.business.storage import ObjectStorageBackend
from app.core.exceptions import AppError
from app.core.money import ZERO, calculate_line, fmt_money, round_money
from app.core.pdf_engine import build_business_header_snapshot, render_business_document_pdf
from app.core.sequences import resolve_fiscal_year
from app.crm.models import Customer
from app.inventory.models import Product
from app.invoicing.models import (
    CreditNote,
    CustomerInvoice,
    CustomerInvoiceItem,
    DebitNote,
    InvoiceTemplate,
)
from app.taxation.service import record_tax_transaction, resolve_effective_tax_rate

# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------


class InvoiceTemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    paper_size: str = Field(default="a4", pattern="^(a4|a5|thermal_58|thermal_80)$")
    show_logo: bool = True
    show_pan_vat: bool = True
    show_bank_details: bool = True
    footer_text: str | None = Field(default=None, max_length=500)
    is_default: bool = False


class InvoiceTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    paper_size: str
    show_logo: bool
    show_pan_vat: bool
    show_bank_details: bool
    footer_text: str | None
    is_default: bool


class InvoiceItemIn(BaseModel):
    product_id: uuid.UUID | None = None
    description: str = Field(..., min_length=1, max_length=250)
    sku: str | None = Field(default=None, max_length=64)
    unit_label: str | None = Field(default="pcs", max_length=24)
    quantity: Decimal = Field(..., gt=0)
    unit_price: Decimal = Field(..., ge=0)
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0)
    tax_category_code: str | None = Field(default="VAT_STD", max_length=40)
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)


class InvoiceCreate(BaseModel):
    invoice_type: str = Field(
        default="tax_invoice", pattern="^(sales_invoice|tax_invoice|proforma_invoice)$"
    )
    customer_id: uuid.UUID
    sales_document_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    prefix: str | None = Field(default=None, max_length=24)
    issue_date: date | None = None
    due_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    tax_inclusive: bool = False
    payment_terms: str | None = Field(default=None, max_length=200)
    notes: str | None = None
    issue_immediately: bool = False
    items: list[InvoiceItemIn] = Field(..., min_length=1)


class InvoiceItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    product_id: uuid.UUID | None
    description: str
    sku: str | None
    unit_label: str | None
    quantity: Decimal
    unit_price: Decimal
    discount_amount: Decimal
    tax_category_code: str | None
    tax_rate: Decimal
    tax_amount: Decimal
    line_total: Decimal


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    invoice_number: str
    invoice_type: str
    customer_id: uuid.UUID
    sales_document_id: uuid.UUID | None
    template_id: uuid.UUID | None
    issue_date: date
    due_date: date
    currency: str
    tax_inclusive: bool
    subtotal: Decimal
    discount_total: Decimal
    taxable_amount: Decimal
    tax_total: Decimal
    grand_total: Decimal
    paid_amount: Decimal
    balance_due: Decimal
    status: str
    payment_terms: str | None
    notes: str | None
    business_snapshot: dict[str, Any]
    customer_snapshot: dict[str, Any]
    journal_entry_id: uuid.UUID | None
    issued_at: datetime | None
    created_at: datetime
    items: list[InvoiceItemOut] = Field(default_factory=list)


class NoteCreate(BaseModel):
    issue_date: date | None = None
    reason: str = Field(..., min_length=2, max_length=500)
    taxable_amount: Decimal = Field(..., gt=0)
    tax_total: Decimal = Field(default=Decimal("0"), ge=0)


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    note_number: str
    invoice_id: uuid.UUID
    customer_id: uuid.UUID
    issue_date: date
    reason: str
    taxable_amount: Decimal
    tax_total: Decimal
    total_amount: Decimal
    status: str
    journal_entry_id: uuid.UUID | None
    created_at: datetime


# ---------------------------------------------------------------------------
# Concurrency-Safe Invoice Numbering
# ---------------------------------------------------------------------------


def next_invoice_number(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    prefix: str,
    fiscal_year: str | None = None,
    pad: int = 5,
) -> str:
    """Transaction-safe atomic increment via PostgreSQL UPSERT on invoice_sequences."""
    fy = (fiscal_year or resolve_fiscal_year(session, tenant_id)).replace("/", "-").replace(" ", "")
    pfx = prefix.strip().upper()[:24]
    seq = int(
        session.execute(
            text(
                """
                INSERT INTO invoice_sequences (id, tenant_id, prefix, fiscal_year, last_number)
                VALUES (:id, :tenant_id, :prefix, :fiscal_year, 1)
                ON CONFLICT (tenant_id, prefix, fiscal_year)
                DO UPDATE SET last_number = invoice_sequences.last_number + 1,
                              updated_at = now()
                RETURNING last_number
                """
            ),
            {"id": uuid.uuid4(), "tenant_id": tenant_id, "prefix": pfx, "fiscal_year": fy},
        ).scalar_one()
    )
    return f"{pfx}-{fy}-{int(seq):0{pad}d}"


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------


def create_invoice_template(
    session: Session, *, tenant_id: uuid.UUID, payload: InvoiceTemplateCreate
) -> InvoiceTemplate:
    if payload.is_default:
        for tpl in session.execute(
            select(InvoiceTemplate).where(
                InvoiceTemplate.tenant_id == tenant_id, InvoiceTemplate.is_default.is_(True)
            )
        ).scalars():
            tpl.is_default = False
    tpl = InvoiceTemplate(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        paper_size=payload.paper_size,
        show_logo=payload.show_logo,
        show_pan_vat=payload.show_pan_vat,
        show_bank_details=payload.show_bank_details,
        footer_text=payload.footer_text,
        is_default=payload.is_default,
    )
    session.add(tpl)
    session.flush()
    session.refresh(tpl)
    session.commit()
    return tpl


def list_invoice_templates(session: Session, tenant_id: uuid.UUID) -> list[InvoiceTemplate]:
    return list(
        session.execute(
            select(InvoiceTemplate)
            .where(InvoiceTemplate.tenant_id == tenant_id)
            .order_by(InvoiceTemplate.is_default.desc(), InvoiceTemplate.name.asc())
        )
        .scalars()
        .all()
    )


# ---------------------------------------------------------------------------
# Customer Invoices
# ---------------------------------------------------------------------------


def _assemble_invoice(session: Session, inv: CustomerInvoice) -> InvoiceOut:
    items = list(
        session.execute(select(CustomerInvoiceItem).where(CustomerInvoiceItem.invoice_id == inv.id))
        .scalars()
        .all()
    )
    return InvoiceOut(
        id=inv.id,
        invoice_number=inv.invoice_number,
        invoice_type=inv.invoice_type,
        customer_id=inv.customer_id,
        sales_document_id=inv.sales_document_id,
        template_id=inv.template_id,
        issue_date=inv.issue_date,
        due_date=inv.due_date,
        currency=inv.currency,
        tax_inclusive=inv.tax_inclusive,
        subtotal=inv.subtotal,
        discount_total=inv.discount_total,
        taxable_amount=inv.taxable_amount,
        tax_total=inv.tax_total,
        grand_total=inv.grand_total,
        paid_amount=inv.paid_amount,
        balance_due=inv.balance_due,
        status=inv.status,
        payment_terms=inv.payment_terms,
        notes=inv.notes,
        business_snapshot=inv.business_snapshot,
        customer_snapshot=inv.customer_snapshot,
        journal_entry_id=inv.journal_entry_id,
        issued_at=inv.issued_at,
        created_at=inv.created_at,
        items=[InvoiceItemOut.model_validate(i) for i in items],
    )


def _issue_invoice_internal(
    session: Session, inv: CustomerInvoice, *, actor_user_id: uuid.UUID
) -> None:
    if inv.status != "draft":
        raise AppError(
            code="INVOICE_ALREADY_ISSUED",
            message=f"Invoice cannot be issued from status '{inv.status}'.",
            status_code=409,
        )
    # Refresh immutable snapshots right at issuance time
    inv.business_snapshot = build_business_header_snapshot(session, inv.tenant_id)
    cust = session.get(Customer, inv.customer_id)
    if cust is not None:
        inv.customer_snapshot = {
            "name": cust.full_name,
            "address": ", ".join(p for p in (cust.municipality, cust.district, cust.country) if p),
            "phone": cust.phone,
            "email": cust.email,
            "tax_id": cust.tax_identifier,
        }

    # Proforma invoices do NOT hit the GL
    if inv.invoice_type != "proforma_invoice" and inv.grand_total > ZERO:
        lines: list[JournalLineIn] = [
            JournalLineIn(
                account_id=get_account_by_code(session, inv.tenant_id, "1100").id,
                debit=inv.grand_total,
                description=f"Invoice {inv.invoice_number}",
                customer_id=inv.customer_id,
            )
        ]
        if inv.taxable_amount > ZERO:
            lines.append(
                JournalLineIn(
                    account_id=get_account_by_code(session, inv.tenant_id, "4000").id,
                    credit=inv.taxable_amount,
                    description=f"Revenue {inv.invoice_number}",
                    customer_id=inv.customer_id,
                )
            )
        if inv.tax_total > ZERO:
            lines.append(
                JournalLineIn(
                    account_id=get_account_by_code(session, inv.tenant_id, "2110").id,
                    credit=inv.tax_total,
                    description=f"Output VAT {inv.invoice_number}",
                    customer_id=inv.customer_id,
                )
            )
        je = create_journal_internal(
            session,
            tenant_id=inv.tenant_id,
            actor_user_id=actor_user_id,
            payload=JournalEntryCreate(
                entry_date=inv.issue_date,
                reference_number=inv.invoice_number,
                description=f"Customer invoice {inv.invoice_number}",
                source_module="invoicing",
                source_id=str(inv.id),
                idempotency_key=f"invoice:{inv.id}",
                post_immediately=True,
                lines=lines,
            ),
        )
        inv.journal_entry_id = je.id

        # Record tax transaction snapshots per item tax category
        items = list(
            session.execute(
                select(CustomerInvoiceItem).where(CustomerInvoiceItem.invoice_id == inv.id)
            )
            .scalars()
            .all()
        )
        for item in items:
            item_taxable = round_money(item.line_total - item.tax_amount)
            record_tax_transaction(
                session,
                tenant_id=inv.tenant_id,
                tax_type="sales",
                source_type="customer_invoice",
                source_id=str(inv.id),
                tx_date=inv.issue_date,
                tax_category_code=item.tax_category_code or "VAT_STD",
                rate_percent_snapshot=item.tax_rate,
                taxable_amount=item_taxable,
                tax_amount=item.tax_amount,
                is_recoverable=False,
                journal_entry_id=je.id,
            )

    inv.status = "issued"
    inv.issued_at = datetime.now(tz=UTC)
    session.flush()
    log_accounting_audit(
        session,
        tenant_id=inv.tenant_id,
        actor_user_id=actor_user_id,
        action="invoice.issued",
        resource_type="customer_invoice",
        resource_id=str(inv.id),
        details={"invoice_number": inv.invoice_number, "grand_total": str(inv.grand_total)},
    )


def create_invoice(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: InvoiceCreate,
) -> InvoiceOut:
    cust = session.get(Customer, payload.customer_id)
    if cust is None or cust.tenant_id != tenant_id:
        raise AppError(code="CUSTOMER_NOT_FOUND", message="Customer not found.", status_code=404)

    settings = session.execute(
        select(BusinessSettings).where(BusinessSettings.tenant_id == tenant_id)
    ).scalar_one_or_none()
    default_prefix = (
        payload.prefix
        or (settings.invoice_prefix if settings and settings.invoice_prefix else None)
        or ("PRO" if payload.invoice_type == "proforma_invoice" else "INV")
    )
    inv_num = next_invoice_number(session, tenant_id=tenant_id, prefix=default_prefix)
    issue_d = payload.issue_date or date.today()
    due_d = payload.due_date or (issue_d + timedelta(days=30))
    currency = (payload.currency or (settings.currency if settings else "NPR")).upper()

    biz_snap = build_business_header_snapshot(session, tenant_id)
    cust_snap = {
        "name": cust.full_name,
        "address": ", ".join(p for p in (cust.municipality, cust.district, cust.country) if p),
        "phone": cust.phone,
        "email": cust.email,
        "tax_id": cust.tax_identifier,
    }

    inv = CustomerInvoice(
        tenant_id=tenant_id,
        invoice_number=inv_num,
        invoice_type=payload.invoice_type,
        customer_id=cust.id,
        sales_document_id=payload.sales_document_id,
        template_id=payload.template_id,
        issue_date=issue_d,
        due_date=due_d,
        currency=currency,
        tax_inclusive=payload.tax_inclusive,
        payment_terms=payload.payment_terms,
        notes=payload.notes,
        status="draft",
        business_snapshot=biz_snap,
        customer_snapshot=cust_snap,
        created_by=actor_user_id,
    )
    session.add(inv)
    session.flush()

    subtotal = disc_tot = taxable_tot = tax_tot = grand_tot = ZERO
    for line in payload.items:
        # Resolve effective-dated tax rate on issue_date unless explicit rate provided
        if line.tax_rate is not None:
            rate = round_money(line.tax_rate)
        elif line.tax_category_code:
            rate, _, _ = resolve_effective_tax_rate(
                session,
                tenant_id=tenant_id,
                category_code=line.tax_category_code,
                as_of_date=issue_d,
            )
        elif line.product_id is not None:
            prod = session.get(Product, line.product_id)
            rate = prod.tax_rate if prod and prod.tenant_id == tenant_id else ZERO
        else:
            rate = ZERO

        try:
            calc = calculate_line(
                quantity=line.quantity,
                unit_price=line.unit_price,
                discount_amount=line.discount_amount,
                tax_rate=rate,
                tax_inclusive=payload.tax_inclusive,
            )
        except ValueError as exc:
            raise AppError(
                code="INVALID_LINE_CALCULATION", message=str(exc), status_code=400
            ) from exc

        subtotal += calc.gross_amount
        disc_tot += calc.discount_amount
        taxable_tot += calc.taxable_amount
        tax_tot += calc.tax_amount
        grand_tot += calc.line_total
        session.add(
            CustomerInvoiceItem(
                tenant_id=tenant_id,
                invoice_id=inv.id,
                product_id=line.product_id,
                description=line.description.strip(),
                sku=line.sku,
                unit_label=line.unit_label,
                quantity=calc.quantity,
                unit_price=calc.unit_price,
                discount_amount=calc.discount_amount,
                tax_category_code=line.tax_category_code,
                tax_rate=calc.tax_rate,
                tax_amount=calc.tax_amount,
                line_total=calc.line_total,
            )
        )

    inv.subtotal = round_money(subtotal)
    inv.discount_total = round_money(disc_tot)
    inv.taxable_amount = round_money(taxable_tot)
    inv.tax_total = round_money(tax_tot)
    inv.grand_total = round_money(grand_tot)
    inv.paid_amount = ZERO
    inv.balance_due = inv.grand_total
    session.flush()

    if payload.issue_immediately:
        _issue_invoice_internal(session, inv, actor_user_id=actor_user_id)

    out = _assemble_invoice(session, inv)
    session.commit()
    return out


def issue_invoice(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, invoice_id: uuid.UUID
) -> InvoiceOut:
    inv = session.execute(
        select(CustomerInvoice)
        .where(CustomerInvoice.id == invoice_id, CustomerInvoice.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if inv is None:
        raise AppError(code="INVOICE_NOT_FOUND", message="Invoice not found.", status_code=404)
    _issue_invoice_internal(session, inv, actor_user_id=actor_user_id)
    out = _assemble_invoice(session, inv)
    session.commit()
    return out


def cancel_invoice(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, invoice_id: uuid.UUID
) -> InvoiceOut:
    inv = session.execute(
        select(CustomerInvoice)
        .where(CustomerInvoice.id == invoice_id, CustomerInvoice.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if inv is None:
        raise AppError(code="INVOICE_NOT_FOUND", message="Invoice not found.", status_code=404)
    if inv.status == "cancelled":
        return _assemble_invoice(session, inv)
    if inv.paid_amount > ZERO:
        raise AppError(
            code="INVOICE_HAS_PAYMENTS",
            message=(
                "Paid or partially paid invoices cannot be cancelled; issue a credit note instead."
            ),
            status_code=409,
        )
    if inv.journal_entry_id is not None:
        reverse_journal_entry(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            journal_id=inv.journal_entry_id,
            reason=f"Cancelled invoice {inv.invoice_number}",
        )
    inv.status = "cancelled"
    inv.balance_due = ZERO
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="invoice.cancelled",
        resource_type="customer_invoice",
        resource_id=str(inv.id),
        details={"invoice_number": inv.invoice_number},
    )
    out = _assemble_invoice(session, inv)
    session.commit()
    return out


def create_share_link_token(
    session: Session, *, tenant_id: uuid.UUID, invoice_id: uuid.UUID
) -> str:
    inv = session.get(CustomerInvoice, invoice_id)
    if inv is None or inv.tenant_id != tenant_id:
        raise AppError(code="INVOICE_NOT_FOUND", message="Invoice not found.", status_code=404)
    raw = secrets.token_urlsafe(32)
    inv.share_token_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    session.commit()
    return raw


def list_invoices(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    status_filter: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[InvoiceOut], int]:
    stmt = select(CustomerInvoice).where(CustomerInvoice.tenant_id == tenant_id)
    if status_filter:
        stmt = stmt.where(CustomerInvoice.status == status_filter)
    total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(CustomerInvoice.issue_date.desc(), CustomerInvoice.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return [_assemble_invoice(session, i) for i in rows], total


def get_invoice(session: Session, tenant_id: uuid.UUID, invoice_id: uuid.UUID) -> InvoiceOut:
    inv = session.get(CustomerInvoice, invoice_id)
    if inv is None or inv.tenant_id != tenant_id:
        raise AppError(code="INVOICE_NOT_FOUND", message="Invoice not found.", status_code=404)
    return _assemble_invoice(session, inv)


# ---------------------------------------------------------------------------
# Credit & Debit Notes
# ---------------------------------------------------------------------------


def create_credit_note(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    payload: NoteCreate,
) -> CreditNote:
    inv = session.execute(
        select(CustomerInvoice)
        .where(CustomerInvoice.id == invoice_id, CustomerInvoice.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if inv is None:
        raise AppError(code="INVOICE_NOT_FOUND", message="Invoice not found.", status_code=404)
    if inv.status == "draft":
        raise AppError(
            code="INVOICE_NOT_ISSUED",
            message="Issue invoice before creating a credit note.",
            status_code=409,
        )

    taxable = round_money(payload.taxable_amount)
    tax = round_money(payload.tax_total)
    total = round_money(taxable + tax)
    num = next_invoice_number(session, tenant_id=tenant_id, prefix="CN")
    idate = payload.issue_date or date.today()

    lines = [
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "4020").id,
            debit=taxable,
            description=f"Credit note {num}",
            customer_id=inv.customer_id,
        )
    ]
    if tax > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "2110").id,
                debit=tax,
                description=f"VAT adjustment {num}",
                customer_id=inv.customer_id,
            )
        )
    lines.append(
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "1100").id,
            credit=total,
            description=f"AR credit {num}",
            customer_id=inv.customer_id,
        )
    )
    je = create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=idate,
            reference_number=num,
            description=f"Credit note {num} for {inv.invoice_number}: {payload.reason}"[:400],
            source_module="credit_note",
            source_id=str(inv.id),
            post_immediately=True,
            lines=lines,
        ),
    )
    note = CreditNote(
        tenant_id=tenant_id,
        note_number=num,
        invoice_id=inv.id,
        customer_id=inv.customer_id,
        issue_date=idate,
        reason=payload.reason,
        taxable_amount=taxable,
        tax_total=tax,
        total_amount=total,
        status="issued",
        journal_entry_id=je.id,
    )
    session.add(note)
    if tax > ZERO:
        record_tax_transaction(
            session,
            tenant_id=tenant_id,
            tax_type="adjustment",
            source_type="credit_note",
            source_id=num,
            tx_date=idate,
            tax_category_code="VAT_ADJ",
            rate_percent_snapshot=ZERO,
            taxable_amount=-taxable,
            tax_amount=-tax,
            is_recoverable=False,
            journal_entry_id=je.id,
        )
    inv.balance_due = round_money(max(ZERO, inv.balance_due - total))
    if inv.balance_due <= ZERO and inv.status in ("issued", "partially_paid"):
        inv.status = "paid"
    session.flush()
    session.refresh(note)
    session.commit()
    return note


def create_debit_note(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    invoice_id: uuid.UUID,
    payload: NoteCreate,
) -> DebitNote:
    inv = session.execute(
        select(CustomerInvoice)
        .where(CustomerInvoice.id == invoice_id, CustomerInvoice.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if inv is None:
        raise AppError(code="INVOICE_NOT_FOUND", message="Invoice not found.", status_code=404)
    taxable = round_money(payload.taxable_amount)
    tax = round_money(payload.tax_total)
    total = round_money(taxable + tax)
    num = next_invoice_number(session, tenant_id=tenant_id, prefix="DN")
    idate = payload.issue_date or date.today()

    lines = [
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "1100").id,
            debit=total,
            description=f"Debit note {num}",
            customer_id=inv.customer_id,
        ),
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "4000").id,
            credit=taxable,
            description=f"Additional charge {num}",
            customer_id=inv.customer_id,
        ),
    ]
    if tax > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "2110").id,
                credit=tax,
                description=f"VAT on debit note {num}",
                customer_id=inv.customer_id,
            )
        )
    je = create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=idate,
            reference_number=num,
            description=f"Debit note {num} for {inv.invoice_number}: {payload.reason}"[:400],
            source_module="debit_note",
            source_id=str(inv.id),
            post_immediately=True,
            lines=lines,
        ),
    )
    note = DebitNote(
        tenant_id=tenant_id,
        note_number=num,
        invoice_id=inv.id,
        customer_id=inv.customer_id,
        issue_date=idate,
        reason=payload.reason,
        taxable_amount=taxable,
        tax_total=tax,
        total_amount=total,
        status="issued",
        journal_entry_id=je.id,
    )
    session.add(note)
    inv.balance_due = round_money(inv.balance_due + total)
    session.flush()
    session.refresh(note)
    session.commit()
    return note


# ---------------------------------------------------------------------------
# PDF Rendering (A4, A5, Thermal 58mm/80mm) strictly from immutable snapshots
# ---------------------------------------------------------------------------


def _render_compact_pdf(
    inv: CustomerInvoice, items: list[CustomerInvoiceItem], paper_size: str
) -> bytes:
    buf = io.BytesIO()
    fs: float
    if paper_size == "thermal_58":
        pagesize: tuple[float, float] = (58 * mm, 210 * mm)
        margins = 4 * mm
        fs = 7.0
    elif paper_size == "thermal_80":
        pagesize = (80 * mm, 210 * mm)
        margins = 5 * mm
        fs = 8
    else:
        pagesize = A5
        margins = 10 * mm
        fs = 8.5

    doc = SimpleDocTemplate(
        buf,
        pagesize=pagesize,
        leftMargin=margins,
        rightMargin=margins,
        topMargin=margins,
        bottomMargin=margins,
        title=inv.invoice_number,
    )
    styles = getSampleStyleSheet()
    st = ParagraphStyle("Compact", parent=styles["Normal"], fontSize=fs, leading=fs + 3)
    biz = inv.business_snapshot or {}
    cust = inv.customer_snapshot or {}
    elems: list[Any] = [
        Paragraph(f"<b>{html.escape(str(biz.get('legal_name', 'Business')))}</b>", st),
        Paragraph(f"Invoice: <b>{html.escape(inv.invoice_number)}</b> | {inv.issue_date}", st),
        Paragraph(f"Bill To: {html.escape(str(cust.get('name', 'Customer')))}", st),
        Spacer(1, 3 * mm),
    ]
    rows = [["Item", "Qty", "Total"]]
    for it in items:
        rows.append([it.description[:24], str(it.quantity), fmt_money(it.line_total)])
    tbl = Table(rows)
    tbl.setStyle(
        TableStyle(
            [
                ("FONTSIZE", (0, 0), (-1, -1), fs - 0.5),
                ("LINEBELOW", (0, 0), (-1, 0), 0.7, colors.black),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ]
        )
    )
    elems.append(tbl)
    elems.append(Spacer(1, 3 * mm))
    elems.append(Paragraph(f"<b>Total: {inv.currency} {fmt_money(inv.grand_total)}</b>", st))
    elems.append(
        Paragraph(
            f"Tax: {inv.currency} {fmt_money(inv.tax_total)} | Due: {fmt_money(inv.balance_due)}",
            st,
        )
    )
    doc.build(elems)
    return buf.getvalue()


def render_invoice_pdf_bytes(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    invoice_id: uuid.UUID,
    paper_size: str | None = None,
    storage: ObjectStorageBackend | None = None,
) -> tuple[bytes, str]:
    inv = session.get(CustomerInvoice, invoice_id)
    if inv is None or inv.tenant_id != tenant_id:
        raise AppError(code="INVOICE_NOT_FOUND", message="Invoice not found.", status_code=404)
    items = list(
        session.execute(select(CustomerInvoiceItem).where(CustomerInvoiceItem.invoice_id == inv.id))
        .scalars()
        .all()
    )

    chosen_size = paper_size
    if not chosen_size and inv.template_id is not None:
        tpl = session.get(InvoiceTemplate, inv.template_id)
        if tpl is not None and tpl.tenant_id == tenant_id:
            chosen_size = tpl.paper_size
    chosen_size = chosen_size or "a4"

    if chosen_size in ("a5", "thermal_58", "thermal_80"):
        return _render_compact_pdf(inv, items, chosen_size), f"{inv.invoice_number}.pdf"

    snap = {
        "document_type": inv.invoice_type,
        "document_title": inv.invoice_type.replace("_", " ").upper(),
        "document_number": inv.invoice_number,
        "document_date": inv.issue_date.isoformat(),
        "valid_until": inv.due_date.isoformat(),
        "status": inv.status,
        "business": inv.business_snapshot,
        "party": {"label": "Bill To", **(inv.customer_snapshot or {})},
        "items": [
            {
                "name": it.description,
                "sku": it.sku,
                "quantity": str(it.quantity),
                "unit_price": str(it.unit_price),
                "discount_amount": str(it.discount_amount),
                "tax_amount": str(it.tax_amount),
                "line_total": str(it.line_total),
            }
            for it in items
        ],
        "totals": {
            "subtotal": str(inv.subtotal),
            "discount_total": str(inv.discount_total),
            "tax_total": str(inv.tax_total),
            "grand_total": str(inv.grand_total),
            "paid_amount": str(inv.paid_amount),
            "balance_due": str(inv.balance_due),
        },
        "notes": inv.notes,
    }
    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == tenant_id, BusinessLogo.is_active.is_(True)
        )
    ).scalar_one_or_none()
    pdf = render_business_document_pdf(
        snapshot=snap,
        tenant_id=tenant_id,
        storage_key_for_logo=logo.storage_key if logo else None,
        storage=storage,
    )
    return pdf, f"{inv.invoice_number}.pdf"
