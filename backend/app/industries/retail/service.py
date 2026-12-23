"""Sub-phase 7A: Retail POS, barcode lookup, cashier sessions, wholesale pricing & dealers."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.accounting.service import post_sale_journal
from app.core.exceptions import AppError
from app.core.money import ZERO, calculate_line, round_money
from app.core.sequences import next_document_number
from app.crm.models import Customer
from app.industries.retail.models import (
    PosSession,
    PosTerminal,
    PosTransaction,
    RetailDealer,
    RetailOutlet,
    RetailPriceList,
    RetailPriceListItem,
)
from app.inventory.models import Product
from app.inventory.service import ensure_default_warehouse, record_stock_movement
from app.sales.models import SalesDocument, SalesDocumentItem


class OutletCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=160)
    warehouse_id: uuid.UUID | None = None
    address: str | None = None


class OutletOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    warehouse_id: uuid.UUID | None
    address: str | None
    is_active: bool


class TerminalCreate(BaseModel):
    terminal_code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=120)
    outlet_id: uuid.UUID | None = None


class TerminalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    terminal_code: str
    name: str
    outlet_id: uuid.UUID | None
    is_active: bool


class PosSessionOpen(BaseModel):
    terminal_id: uuid.UUID
    opening_cash: Decimal = Field(default=Decimal("0"), ge=0)


class PosSessionClose(BaseModel):
    closing_cash: Decimal = Field(..., ge=0)


class PosSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    terminal_id: uuid.UUID
    cashier_user_id: uuid.UUID
    opening_cash: Decimal
    expected_cash: Decimal
    closing_cash: Decimal | None
    cash_variance: Decimal | None
    status: str
    opened_at: datetime
    closed_at: datetime | None


class PosCartLine(BaseModel):
    product_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)
    unit_price: Decimal | None = Field(default=None, ge=0)
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0)


class PosCheckoutRequest(BaseModel):
    session_id: uuid.UUID
    customer_id: uuid.UUID | None = None
    payment_method: str = Field(default="cash", max_length=40)
    is_credit_sale: bool = False
    amount_tendered: Decimal = Field(default=Decimal("0"), ge=0)
    tax_inclusive: bool = False
    idempotency_key: str | None = Field(default=None, max_length=120)
    items: list[PosCartLine] = Field(..., min_length=1)


class PosTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    session_id: uuid.UUID
    receipt_number: str
    sales_document_id: uuid.UUID | None
    customer_id: uuid.UUID | None
    tx_type: str
    payment_method: str
    subtotal: Decimal
    discount_total: Decimal
    tax_total: Decimal
    grand_total: Decimal
    amount_tendered: Decimal
    change_due: Decimal
    created_at: datetime


class PriceListItemIn(BaseModel):
    product_id: uuid.UUID
    min_qty: Decimal = Field(default=Decimal("1"), gt=0)
    unit_price: Decimal = Field(..., ge=0)


class PriceListCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=140)
    tier_type: str = Field(default="wholesale", max_length=24)
    customer_id: uuid.UUID | None = None
    items: list[PriceListItemIn] = Field(default_factory=list)


class PriceListOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    tier_type: str
    customer_id: uuid.UUID | None
    is_active: bool


class DealerCreate(BaseModel):
    customer_id: uuid.UUID
    dealer_type: str = Field(default="dealer", max_length=24)
    territory: str | None = None
    sales_rep_name: str | None = None
    credit_limit: Decimal = Field(default=Decimal("0"), ge=0)


class DealerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    customer_id: uuid.UUID
    dealer_type: str
    territory: str | None
    sales_rep_name: str | None
    credit_limit: Decimal
    is_active: bool


def _ensure_walk_in_customer(session: Session, tenant_id: uuid.UUID) -> Customer:
    cust = session.execute(
        select(Customer).where(Customer.tenant_id == tenant_id, Customer.customer_code == "WALK-IN")
    ).scalar_one_or_none()
    if cust is not None:
        return cust
    cust = Customer(
        tenant_id=tenant_id,
        customer_code="WALK-IN",
        customer_type="individual",
        full_name="Walk-In Customer",
        status="active",
    )
    session.add(cust)
    session.flush()
    return cust


def create_outlet(session: Session, *, tenant_id: uuid.UUID, payload: OutletCreate) -> RetailOutlet:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(RetailOutlet.id).where(
            RetailOutlet.tenant_id == tenant_id, RetailOutlet.code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="OUTLET_EXISTS", message="Outlet code already exists.", status_code=409)
    wh_id = payload.warehouse_id or ensure_default_warehouse(session, tenant_id).id
    outlet = RetailOutlet(
        tenant_id=tenant_id,
        code=code,
        name=payload.name.strip(),
        warehouse_id=wh_id,
        address=payload.address,
    )
    session.add(outlet)
    session.flush()
    session.refresh(outlet)
    session.commit()
    return outlet


def list_outlets(session: Session, tenant_id: uuid.UUID) -> list[RetailOutlet]:
    return list(
        session.execute(
            select(RetailOutlet)
            .where(RetailOutlet.tenant_id == tenant_id)
            .order_by(RetailOutlet.code)
        )
        .scalars()
        .all()
    )


def create_terminal(
    session: Session, *, tenant_id: uuid.UUID, payload: TerminalCreate
) -> PosTerminal:
    code = payload.terminal_code.strip().upper()
    dup = session.execute(
        select(PosTerminal.id).where(
            PosTerminal.tenant_id == tenant_id, PosTerminal.terminal_code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="TERMINAL_EXISTS", message="Terminal code already exists.", status_code=409
        )
    term = PosTerminal(
        tenant_id=tenant_id,
        terminal_code=code,
        name=payload.name.strip(),
        outlet_id=payload.outlet_id,
    )
    session.add(term)
    session.flush()
    session.refresh(term)
    session.commit()
    return term


def list_terminals(session: Session, tenant_id: uuid.UUID) -> list[PosTerminal]:
    return list(
        session.execute(
            select(PosTerminal)
            .where(PosTerminal.tenant_id == tenant_id)
            .order_by(PosTerminal.terminal_code)
        )
        .scalars()
        .all()
    )


def open_pos_session(
    session: Session, *, tenant_id: uuid.UUID, cashier_user_id: uuid.UUID, payload: PosSessionOpen
) -> PosSession:
    term = session.get(PosTerminal, payload.terminal_id)
    if term is None or term.tenant_id != tenant_id:
        raise AppError(
            code="TERMINAL_NOT_FOUND", message="POS terminal not found.", status_code=404
        )
    open_existing = session.execute(
        select(PosSession.id).where(
            PosSession.tenant_id == tenant_id,
            PosSession.terminal_id == term.id,
            PosSession.status == "open",
        )
    ).scalar_one_or_none()
    if open_existing is not None:
        raise AppError(
            code="SESSION_ALREADY_OPEN",
            message="Close the active cashier session on this terminal first.",
            status_code=409,
        )
    opening = round_money(payload.opening_cash)
    sess = PosSession(
        tenant_id=tenant_id,
        terminal_id=term.id,
        cashier_user_id=cashier_user_id,
        opening_cash=opening,
        expected_cash=opening,
        status="open",
    )
    session.add(sess)
    session.flush()
    session.refresh(sess)
    session.commit()
    return sess


def close_pos_session(
    session: Session, *, tenant_id: uuid.UUID, session_id: uuid.UUID, payload: PosSessionClose
) -> PosSession:
    sess = session.execute(
        select(PosSession)
        .where(PosSession.id == session_id, PosSession.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if sess is None:
        raise AppError(code="SESSION_NOT_FOUND", message="POS session not found.", status_code=404)
    if sess.status == "closed":
        return sess
    closing = round_money(payload.closing_cash)
    sess.closing_cash = closing
    sess.cash_variance = round_money(closing - sess.expected_cash)
    sess.status = "closed"
    sess.closed_at = datetime.now(tz=UTC)
    session.flush()
    session.refresh(sess)
    session.commit()
    return sess


def list_pos_sessions(session: Session, tenant_id: uuid.UUID) -> list[PosSession]:
    return list(
        session.execute(
            select(PosSession)
            .where(PosSession.tenant_id == tenant_id)
            .order_by(PosSession.opened_at.desc())
        )
        .scalars()
        .all()
    )


def barcode_lookup(session: Session, *, tenant_id: uuid.UUID, query: str) -> list[dict[str, Any]]:
    q = f"%{query.strip()}%"
    rows = (
        session.execute(
            select(Product)
            .where(
                Product.tenant_id == tenant_id,
                or_(
                    Product.barcode == query.strip(),
                    Product.sku == query.strip(),
                    Product.name.ilike(q),
                ),
            )
            .limit(20)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(p.id),
            "sku": p.sku,
            "barcode": p.barcode,
            "name": p.name,
            "selling_price": str(p.selling_price),
            "tax_rate": str(p.tax_rate),
            "track_inventory": p.track_inventory,
        }
        for p in rows
    ]


def checkout_pos(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: PosCheckoutRequest,
) -> PosTransaction:
    if payload.idempotency_key:
        existing = session.execute(
            select(PosTransaction).where(
                PosTransaction.tenant_id == tenant_id,
                PosTransaction.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

    sess = session.execute(
        select(PosSession)
        .where(PosSession.id == payload.session_id, PosSession.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if sess is None:
        raise AppError(code="SESSION_NOT_FOUND", message="POS session not found.", status_code=404)
    if sess.status != "open":
        raise AppError(code="SESSION_CLOSED", message="POS session is closed.", status_code=409)

    cust = (
        session.get(Customer, payload.customer_id)
        if payload.customer_id is not None
        else _ensure_walk_in_customer(session, tenant_id)
    )
    if cust is None or cust.tenant_id != tenant_id:
        raise AppError(code="CUSTOMER_NOT_FOUND", message="Customer not found.", status_code=404)

    term = session.get(PosTerminal, sess.terminal_id)
    outlet = session.get(RetailOutlet, term.outlet_id) if term and term.outlet_id else None
    wh_id = (
        outlet.warehouse_id
        if outlet and outlet.warehouse_id
        else ensure_default_warehouse(session, tenant_id).id
    )

    rcpt_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="pos_receipt", prefix="POS"
    )
    sdoc = SalesDocument(
        tenant_id=tenant_id,
        document_number=rcpt_num,
        document_type="sales_invoice",
        customer_id=cust.id,
        warehouse_id=wh_id,
        document_date=date.today(),
        tax_inclusive=payload.tax_inclusive,
        is_credit_sale=payload.is_credit_sale,
        payment_method=payload.payment_method,
        status="draft",
        created_by=actor_user_id,
    )
    session.add(sdoc)
    session.flush()

    subtotal = disc_tot = tax_tot = grand_tot = cogs_tot = ZERO
    for line in payload.items:
        prod = session.get(Product, line.product_id)
        if prod is None or prod.tenant_id != tenant_id:
            raise AppError(code="PRODUCT_NOT_FOUND", message="Product not found.", status_code=404)
        price = line.unit_price if line.unit_price is not None else prod.selling_price
        calc = calculate_line(
            quantity=line.quantity,
            unit_price=price,
            discount_amount=line.discount_amount,
            tax_rate=prod.tax_rate,
            tax_inclusive=payload.tax_inclusive,
        )
        subtotal += calc.gross_amount
        disc_tot += calc.discount_amount
        tax_tot += calc.tax_amount
        grand_tot += calc.line_total
        unit_cost = ZERO
        if prod.track_inventory:
            mov = record_stock_movement(
                session,
                tenant_id=tenant_id,
                warehouse_id=wh_id,
                product=prod,
                movement_type="sales_dispatch",
                quantity_delta=-calc.quantity,
                reference_type="pos_transaction",
                reference_id=rcpt_num,
                idempotency_key=f"pos:{rcpt_num}:{prod.id}:{uuid.uuid4().hex[:8]}",
                notes=f"POS checkout {rcpt_num}",
                performed_by=actor_user_id,
            )
            unit_cost = mov.unit_cost
            cogs_tot += round_money(calc.quantity * unit_cost)
        session.add(
            SalesDocumentItem(
                tenant_id=tenant_id,
                sales_document_id=sdoc.id,
                product_id=prod.id,
                product_name_snapshot=prod.name,
                sku_snapshot=prod.sku,
                quantity=calc.quantity,
                unit_price=calc.unit_price,
                discount_amount=calc.discount_amount,
                tax_rate=calc.tax_rate,
                tax_amount=calc.tax_amount,
                line_total=calc.line_total,
                unit_cost_snapshot=unit_cost,
            )
        )

    sdoc.subtotal = round_money(subtotal)
    sdoc.discount_total = round_money(disc_tot)
    sdoc.tax_total = round_money(tax_tot)
    sdoc.grand_total = round_money(grand_tot)
    paid = ZERO if payload.is_credit_sale else sdoc.grand_total
    sdoc.paid_amount = paid
    sdoc.balance_due = round_money(sdoc.grand_total - paid)
    sdoc.status = "paid" if sdoc.balance_due <= ZERO else "confirmed"
    sdoc.confirmed_at = datetime.now(tz=UTC)
    session.flush()

    tendered = round_money(payload.amount_tendered) if payload.amount_tendered > ZERO else paid
    change = round_money(max(ZERO, tendered - paid))
    if not payload.is_credit_sale and payload.payment_method == "cash":
        sess.expected_cash = round_money(sess.expected_cash + paid)

    post_sale_journal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        sales_doc_id=sdoc.id,
        document_number=rcpt_num,
        entry_date=sdoc.document_date,
        customer_id=cust.id,
        subtotal_net=round_money(sdoc.grand_total - sdoc.tax_total),
        tax_total=sdoc.tax_total,
        grand_total=sdoc.grand_total,
        paid_amount=paid,
        cogs_total=round_money(cogs_tot),
        payment_method=payload.payment_method,
    )

    tx = PosTransaction(
        tenant_id=tenant_id,
        session_id=sess.id,
        receipt_number=rcpt_num,
        sales_document_id=sdoc.id,
        customer_id=cust.id,
        tx_type="sale",
        payment_method=payload.payment_method,
        subtotal=sdoc.subtotal,
        discount_total=sdoc.discount_total,
        tax_total=sdoc.tax_total,
        grand_total=sdoc.grand_total,
        amount_tendered=tendered,
        change_due=change,
        idempotency_key=payload.idempotency_key,
    )
    session.add(tx)
    session.flush()
    session.refresh(tx)
    session.commit()
    return tx


def create_price_list(
    session: Session, *, tenant_id: uuid.UUID, payload: PriceListCreate
) -> RetailPriceList:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(RetailPriceList.id).where(
            RetailPriceList.tenant_id == tenant_id, RetailPriceList.code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="PRICE_LIST_EXISTS", message="Price list code exists.", status_code=409)
    pl = RetailPriceList(
        tenant_id=tenant_id,
        code=code,
        name=payload.name.strip(),
        tier_type=payload.tier_type,
        customer_id=payload.customer_id,
    )
    session.add(pl)
    session.flush()
    for it in payload.items:
        session.add(
            RetailPriceListItem(
                tenant_id=tenant_id,
                price_list_id=pl.id,
                product_id=it.product_id,
                min_qty=round_money(it.min_qty),
                unit_price=round_money(it.unit_price),
            )
        )
    session.flush()
    session.refresh(pl)
    session.commit()
    return pl


def list_price_lists(session: Session, tenant_id: uuid.UUID) -> list[RetailPriceList]:
    return list(
        session.execute(select(RetailPriceList).where(RetailPriceList.tenant_id == tenant_id))
        .scalars()
        .all()
    )


def create_dealer(session: Session, *, tenant_id: uuid.UUID, payload: DealerCreate) -> RetailDealer:
    cust = session.get(Customer, payload.customer_id)
    if cust is None or cust.tenant_id != tenant_id:
        raise AppError(code="CUSTOMER_NOT_FOUND", message="Customer not found.", status_code=404)
    dealer = RetailDealer(
        tenant_id=tenant_id,
        customer_id=cust.id,
        dealer_type=payload.dealer_type,
        territory=payload.territory,
        sales_rep_name=payload.sales_rep_name,
        credit_limit=round_money(payload.credit_limit),
    )
    session.add(dealer)
    session.flush()
    session.refresh(dealer)
    session.commit()
    return dealer


def list_dealers(session: Session, tenant_id: uuid.UUID) -> list[RetailDealer]:
    return list(
        session.execute(select(RetailDealer).where(RetailDealer.tenant_id == tenant_id))
        .scalars()
        .all()
    )


def get_retail_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    tx_count = int(
        session.execute(
            select(func.count(PosTransaction.id)).where(PosTransaction.tenant_id == tenant_id)
        ).scalar_one()
    )
    tx_total = Decimal(
        str(
            session.execute(
                select(func.coalesce(func.sum(PosTransaction.grand_total), 0)).where(
                    PosTransaction.tenant_id == tenant_id, PosTransaction.tx_type == "sale"
                )
            ).scalar_one()
        )
    )
    open_sessions = int(
        session.execute(
            select(func.count(PosSession.id)).where(
                PosSession.tenant_id == tenant_id, PosSession.status == "open"
            )
        ).scalar_one()
    )
    return {
        "pos_transactions": tx_count,
        "pos_sales_total": str(round_money(tx_total)),
        "open_sessions": open_sessions,
        "outlets": len(list_outlets(session, tenant_id)),
        "price_lists": len(list_price_lists(session, tenant_id)),
        "dealers": len(list_dealers(session, tenant_id)),
    }
