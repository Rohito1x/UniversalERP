"""Sales, quotation, order, cancellation, return & branded PDF snapshot services."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_tenant_event
from app.business.models import BusinessLogo
from app.business.storage import ObjectStorageBackend
from app.core.documents_models import BusinessDocumentSnapshot
from app.core.exceptions import AppError
from app.core.money import ZERO, calculate_line, round_money
from app.core.pdf_engine import build_business_header_snapshot, render_business_document_pdf
from app.core.sequences import next_document_number
from app.crm.models import Customer, PartyPayment
from app.crm.schemas import RecordPaymentRequest
from app.inventory.models import Product, ProductVariant
from app.inventory.service import ensure_default_warehouse, record_stock_movement
from app.sales.models import (
    Order,
    OrderItem,
    Quotation,
    QuotationItem,
    SalesDocument,
    SalesDocumentItem,
    SalesReturn,
    SalesReturnItem,
)
from app.sales.schemas import (
    OrderCreate,
    OrderOut,
    QuotationCreate,
    QuotationOut,
    SalesDocumentCreate,
    SalesDocumentItemOut,
    SalesDocumentOut,
    SalesLineIn,
    SalesLineOut,
    SalesReturnCreate,
    SalesReturnOut,
)


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _resolve_line(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    line: SalesLineIn,
    tax_inclusive: bool,
) -> tuple[Product, ProductVariant | None, str, str, Decimal, Decimal, Decimal, Decimal, Decimal]:
    prod = session.get(Product, line.product_id)
    if prod is None or prod.tenant_id != tenant_id:
        raise AppError(code="PRODUCT_NOT_FOUND", message="Product not found.", status_code=404)
    variant: ProductVariant | None = None
    name_snap = prod.name
    sku_snap = prod.sku
    default_price = prod.selling_price

    if line.variant_id is not None:
        variant = session.get(ProductVariant, line.variant_id)
        if variant is None or variant.tenant_id != tenant_id or variant.product_id != prod.id:
            raise AppError(
                code="VARIANT_NOT_FOUND", message="Product variant not found.", status_code=404
            )
        name_snap = f"{prod.name} — {variant.variant_name}"
        sku_snap = variant.sku
        if variant.selling_price is not None:
            default_price = variant.selling_price

    price = line.unit_price if line.unit_price is not None else default_price
    rate = line.tax_rate if line.tax_rate is not None else prod.tax_rate
    try:
        calc = calculate_line(
            quantity=line.quantity,
            unit_price=price,
            discount_amount=line.discount_amount,
            tax_rate=rate,
            tax_inclusive=tax_inclusive,
        )
    except ValueError as exc:
        raise AppError(code="INVALID_LINE_CALCULATION", message=str(exc), status_code=400) from exc

    return (
        prod,
        variant,
        name_snap,
        sku_snap,
        calc.unit_price,
        calc.discount_amount,
        calc.tax_rate,
        calc.tax_amount,
        calc.line_total,
    )


def _persist_snapshot(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    document_type: str,
    document_title: str,
    document_id: uuid.UUID,
    document_number: str,
    document_date: date,
    doc_status: str,
    customer: Customer,
    items: list[dict[str, Any]],
    subtotal: Decimal,
    discount_total: Decimal,
    tax_total: Decimal,
    grand_total: Decimal,
    paid_amount: Decimal | None = None,
    balance_due: Decimal | None = None,
    valid_until: date | None = None,
    notes: str | None = None,
    actor_user_id: uuid.UUID | None = None,
) -> BusinessDocumentSnapshot:
    biz = build_business_header_snapshot(session, tenant_id)
    snapshot_json: dict[str, Any] = {
        "document_type": document_type,
        "document_title": document_title,
        "document_number": document_number,
        "document_date": document_date.isoformat(),
        "valid_until": valid_until.isoformat() if valid_until else None,
        "status": doc_status,
        "business": biz,
        "party": {
            "label": "Bill To",
            "name": customer.full_name,
            "address": ", ".join(
                p for p in (customer.municipality, customer.district, customer.country) if p
            ),
            "phone": customer.phone,
            "email": customer.email,
            "tax_id": customer.tax_identifier,
        },
        "items": items,
        "totals": {
            "subtotal": str(subtotal),
            "discount_total": str(discount_total),
            "tax_total": str(tax_total),
            "grand_total": str(grand_total),
            "paid_amount": str(paid_amount) if paid_amount is not None else None,
            "balance_due": str(balance_due) if balance_due is not None else None,
        },
        "notes": notes,
    }
    snap = BusinessDocumentSnapshot(
        tenant_id=tenant_id,
        document_type=document_type,
        document_id=document_id,
        document_number=document_number,
        snapshot_json=snapshot_json,
        created_by=actor_user_id,
    )
    session.add(snap)
    session.flush()
    return snap


# ---------------------------------------------------------------------------
# Quotations
# ---------------------------------------------------------------------------


def _assemble_quotation(session: Session, q: Quotation) -> QuotationOut:
    items = list(
        session.execute(select(QuotationItem).where(QuotationItem.quotation_id == q.id))
        .scalars()
        .all()
    )
    return QuotationOut(
        id=q.id,
        quotation_number=q.quotation_number,
        customer_id=q.customer_id,
        quotation_date=q.quotation_date,
        valid_until=q.valid_until,
        tax_inclusive=q.tax_inclusive,
        subtotal=q.subtotal,
        discount_total=q.discount_total,
        tax_total=q.tax_total,
        grand_total=q.grand_total,
        status=q.status,
        converted_order_id=q.converted_order_id,
        notes=q.notes,
        created_at=q.created_at,
        items=[SalesLineOut.model_validate(i) for i in items],
    )


def create_quotation(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: QuotationCreate,
) -> QuotationOut:
    cust = session.get(Customer, payload.customer_id)
    if cust is None or cust.tenant_id != tenant_id:
        raise AppError(code="CUSTOMER_NOT_FOUND", message="Customer not found.", status_code=404)

    q_num = next_document_number(session, tenant_id=tenant_id, doc_type="quotation", prefix="QTN")
    q = Quotation(
        tenant_id=tenant_id,
        quotation_number=q_num,
        customer_id=cust.id,
        quotation_date=payload.quotation_date or date.today(),
        valid_until=payload.valid_until,
        tax_inclusive=payload.tax_inclusive,
        notes=payload.notes,
        status="draft",
        created_by=actor_user_id,
    )
    session.add(q)
    session.flush()

    subtotal = ZERO
    disc_tot = ZERO
    tax_tot = ZERO
    grand_tot = ZERO
    snap_items: list[dict[str, Any]] = []

    for line in payload.items:
        prod, var, name_s, sku_s, price, disc, rate, tax, total = _resolve_line(
            session, tenant_id=tenant_id, line=line, tax_inclusive=payload.tax_inclusive
        )
        qty = round_money(line.quantity)
        subtotal += round_money(qty * price)
        disc_tot += disc
        tax_tot += tax
        grand_tot += total
        session.add(
            QuotationItem(
                tenant_id=tenant_id,
                quotation_id=q.id,
                product_id=prod.id,
                variant_id=var.id if var else None,
                product_name_snapshot=name_s,
                sku_snapshot=sku_s,
                quantity=qty,
                unit_price=price,
                discount_amount=disc,
                tax_rate=rate,
                tax_amount=tax,
                line_total=total,
            )
        )
        snap_items.append(
            {
                "name": name_s,
                "sku": sku_s,
                "quantity": str(qty),
                "unit_price": str(price),
                "discount_amount": str(disc),
                "tax_amount": str(tax),
                "line_total": str(total),
            }
        )

    q.subtotal = round_money(subtotal)
    q.discount_total = round_money(disc_tot)
    q.tax_total = round_money(tax_tot)
    q.grand_total = round_money(grand_tot)
    session.flush()

    _persist_snapshot(
        session,
        tenant_id=tenant_id,
        document_type="quotation",
        document_title="QUOTATION",
        document_id=q.id,
        document_number=q.quotation_number,
        document_date=q.quotation_date,
        doc_status=q.status,
        customer=cust,
        items=snap_items,
        subtotal=q.subtotal,
        discount_total=q.discount_total,
        tax_total=q.tax_total,
        grand_total=q.grand_total,
        valid_until=q.valid_until,
        notes=q.notes,
        actor_user_id=actor_user_id,
    )
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="quotation.created",
        resource_type="quotation",
        resource_id=str(q.id),
    )
    out = _assemble_quotation(session, q)
    session.commit()
    return out


def list_quotations(session: Session, tenant_id: uuid.UUID) -> list[QuotationOut]:
    rows = (
        session.execute(
            select(Quotation)
            .where(Quotation.tenant_id == tenant_id)
            .order_by(Quotation.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_assemble_quotation(session, q) for q in rows]


def get_quotation(session: Session, tenant_id: uuid.UUID, quotation_id: uuid.UUID) -> QuotationOut:
    q = session.get(Quotation, quotation_id)
    if q is None or q.tenant_id != tenant_id:
        raise AppError(code="QUOTATION_NOT_FOUND", message="Quotation not found.", status_code=404)
    return _assemble_quotation(session, q)


def convert_quotation_to_order(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    quotation_id: uuid.UUID,
    warehouse_id: uuid.UUID | None = None,
) -> OrderOut:
    q = session.execute(
        select(Quotation)
        .where(Quotation.id == quotation_id, Quotation.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if q is None:
        raise AppError(code="QUOTATION_NOT_FOUND", message="Quotation not found.", status_code=404)
    if q.status == "converted" and q.converted_order_id is not None:
        existing_ord = session.get(Order, q.converted_order_id)
        if existing_ord is not None:
            return _assemble_order(session, existing_ord)
    if q.status in ("rejected", "expired"):
        raise AppError(
            code="QUOTATION_NOT_CONVERTIBLE",
            message=f"Cannot convert quotation in status '{q.status}'.",
            status_code=409,
        )

    ord_num = next_document_number(session, tenant_id=tenant_id, doc_type="order", prefix="ORD")
    order = Order(
        tenant_id=tenant_id,
        order_number=ord_num,
        customer_id=q.customer_id,
        quotation_id=q.id,
        warehouse_id=warehouse_id,
        order_date=date.today(),
        tax_inclusive=q.tax_inclusive,
        subtotal=q.subtotal,
        discount_total=q.discount_total,
        tax_total=q.tax_total,
        grand_total=q.grand_total,
        status="confirmed",
        notes=q.notes,
        created_by=actor_user_id,
    )
    session.add(order)
    session.flush()

    q_items = (
        session.execute(select(QuotationItem).where(QuotationItem.quotation_id == q.id))
        .scalars()
        .all()
    )
    for qi in q_items:
        session.add(
            OrderItem(
                tenant_id=tenant_id,
                order_id=order.id,
                product_id=qi.product_id,
                variant_id=qi.variant_id,
                product_name_snapshot=qi.product_name_snapshot,
                sku_snapshot=qi.sku_snapshot,
                quantity=qi.quantity,
                unit_price=qi.unit_price,
                discount_amount=qi.discount_amount,
                tax_rate=qi.tax_rate,
                tax_amount=qi.tax_amount,
                line_total=qi.line_total,
            )
        )

    q.status = "converted"
    q.converted_order_id = order.id
    session.flush()
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="quotation.converted",
        resource_type="quotation",
        resource_id=str(q.id),
        metadata={"order_id": str(order.id)},
    )
    out = _assemble_order(session, order)
    session.commit()
    return out


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------


def _assemble_order(session: Session, o: Order) -> OrderOut:
    items = list(
        session.execute(select(OrderItem).where(OrderItem.order_id == o.id)).scalars().all()
    )
    return OrderOut(
        id=o.id,
        order_number=o.order_number,
        customer_id=o.customer_id,
        quotation_id=o.quotation_id,
        warehouse_id=o.warehouse_id,
        order_date=o.order_date,
        tax_inclusive=o.tax_inclusive,
        subtotal=o.subtotal,
        discount_total=o.discount_total,
        tax_total=o.tax_total,
        grand_total=o.grand_total,
        status=o.status,
        notes=o.notes,
        created_at=o.created_at,
        items=[SalesLineOut.model_validate(i) for i in items],
    )


def create_order(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: OrderCreate
) -> OrderOut:
    cust = session.get(Customer, payload.customer_id)
    if cust is None or cust.tenant_id != tenant_id:
        raise AppError(code="CUSTOMER_NOT_FOUND", message="Customer not found.", status_code=404)
    ord_num = next_document_number(session, tenant_id=tenant_id, doc_type="order", prefix="ORD")
    order = Order(
        tenant_id=tenant_id,
        order_number=ord_num,
        customer_id=cust.id,
        warehouse_id=payload.warehouse_id,
        order_date=payload.order_date or date.today(),
        tax_inclusive=payload.tax_inclusive,
        notes=payload.notes,
        status="draft",
        created_by=actor_user_id,
    )
    session.add(order)
    session.flush()
    subtotal = disc_tot = tax_tot = grand_tot = ZERO
    for line in payload.items:
        prod, var, name_s, sku_s, price, disc, rate, tax, total = _resolve_line(
            session, tenant_id=tenant_id, line=line, tax_inclusive=payload.tax_inclusive
        )
        qty = round_money(line.quantity)
        subtotal += round_money(qty * price)
        disc_tot += disc
        tax_tot += tax
        grand_tot += total
        session.add(
            OrderItem(
                tenant_id=tenant_id,
                order_id=order.id,
                product_id=prod.id,
                variant_id=var.id if var else None,
                product_name_snapshot=name_s,
                sku_snapshot=sku_s,
                quantity=qty,
                unit_price=price,
                discount_amount=disc,
                tax_rate=rate,
                tax_amount=tax,
                line_total=total,
            )
        )
    order.subtotal = round_money(subtotal)
    order.discount_total = round_money(disc_tot)
    order.tax_total = round_money(tax_tot)
    order.grand_total = round_money(grand_tot)
    session.flush()
    out = _assemble_order(session, order)
    session.commit()
    return out


def list_orders(session: Session, tenant_id: uuid.UUID) -> list[OrderOut]:
    rows = (
        session.execute(
            select(Order).where(Order.tenant_id == tenant_id).order_by(Order.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_assemble_order(session, o) for o in rows]


def update_order_status(
    session: Session, *, tenant_id: uuid.UUID, order_id: uuid.UUID, next_status: str
) -> OrderOut:
    allowed = ("draft", "confirmed", "processing", "fulfilled", "cancelled")
    if next_status not in allowed:
        raise AppError(code="INVALID_STATUS", message="Unsupported order status.", status_code=400)
    order = session.get(Order, order_id)
    if order is None or order.tenant_id != tenant_id:
        raise AppError(code="ORDER_NOT_FOUND", message="Order not found.", status_code=404)
    order.status = next_status
    session.flush()
    out = _assemble_order(session, order)
    session.commit()
    return out


# ---------------------------------------------------------------------------
# Sales Documents, Confirmation, Cancellation, Returns & Payments
# ---------------------------------------------------------------------------


def _assemble_sales_doc(session: Session, doc: SalesDocument) -> SalesDocumentOut:
    items = list(
        session.execute(
            select(SalesDocumentItem).where(SalesDocumentItem.sales_document_id == doc.id)
        )
        .scalars()
        .all()
    )
    return SalesDocumentOut(
        id=doc.id,
        document_number=doc.document_number,
        document_type=doc.document_type,
        customer_id=doc.customer_id,
        warehouse_id=doc.warehouse_id,
        order_id=doc.order_id,
        document_date=doc.document_date,
        tax_inclusive=doc.tax_inclusive,
        is_credit_sale=doc.is_credit_sale,
        payment_method=doc.payment_method,
        subtotal=doc.subtotal,
        discount_total=doc.discount_total,
        tax_total=doc.tax_total,
        grand_total=doc.grand_total,
        paid_amount=doc.paid_amount,
        balance_due=doc.balance_due,
        status=doc.status,
        notes=doc.notes,
        confirmed_at=doc.confirmed_at,
        cancelled_at=doc.cancelled_at,
        created_at=doc.created_at,
        items=[SalesDocumentItemOut.model_validate(i) for i in items],
    )


def _confirm_sales_doc_internal(
    session: Session, doc: SalesDocument, *, actor_user_id: uuid.UUID
) -> None:
    cust = session.get(Customer, doc.customer_id)
    assert cust is not None

    # Enforce credit limit on credit sales if configured
    if doc.is_credit_sale and cust.credit_limit > ZERO and doc.balance_due > ZERO:
        current_due = session.execute(
            select(func.coalesce(func.sum(SalesDocument.balance_due), 0)).where(
                SalesDocument.tenant_id == doc.tenant_id,
                SalesDocument.customer_id == cust.id,
                SalesDocument.status.in_(("confirmed", "partially_paid")),
                SalesDocument.id != doc.id,
            )
        ).scalar_one()
        projected = round_money(cust.opening_balance + Decimal(str(current_due)) + doc.balance_due)
        if projected > cust.credit_limit:
            raise AppError(
                code="CREDIT_LIMIT_EXCEEDED",
                message=(
                    f"Sale exceeds customer credit limit ({cust.credit_limit}). "
                    f"Projected balance: {projected}."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

    wh_id = doc.warehouse_id or ensure_default_warehouse(session, doc.tenant_id).id
    doc.warehouse_id = wh_id

    items = list(
        session.execute(
            select(SalesDocumentItem).where(SalesDocumentItem.sales_document_id == doc.id)
        )
        .scalars()
        .all()
    )
    snap_items: list[dict[str, Any]] = []
    cogs_total = ZERO
    for item in items:
        prod = session.get(Product, item.product_id)
        assert prod is not None
        if prod.track_inventory and doc.document_type in (
            "sales_invoice",
            "delivery_note",
            "sales_order",
        ):
            mov = record_stock_movement(
                session,
                tenant_id=doc.tenant_id,
                warehouse_id=wh_id,
                product=prod,
                variant_id=item.variant_id,
                movement_type="sales_dispatch",
                quantity_delta=-item.quantity,
                reference_type="sales_document",
                reference_id=str(doc.id),
                idempotency_key=f"sale-dispatch:{doc.id}:{item.id}",
                notes=f"Dispatch for {doc.document_number}",
                performed_by=actor_user_id,
            )
            item.unit_cost_snapshot = mov.unit_cost
            cogs_total += round_money(item.quantity * mov.unit_cost)
        snap_items.append(
            {
                "name": item.product_name_snapshot,
                "sku": item.sku_snapshot,
                "quantity": str(item.quantity),
                "unit_price": str(item.unit_price),
                "discount_amount": str(item.discount_amount),
                "tax_amount": str(item.tax_amount),
                "line_total": str(item.line_total),
            }
        )

    if doc.balance_due <= ZERO:
        doc.status = "paid"
    elif doc.paid_amount > ZERO:
        doc.status = "partially_paid"
    else:
        doc.status = "confirmed"
    doc.confirmed_at = _utc_now()
    session.flush()

    if doc.document_type == "sales_invoice":
        from app.accounting.service import post_sale_journal

        net_revenue = round_money(doc.grand_total - doc.tax_total)
        post_sale_journal(
            session,
            tenant_id=doc.tenant_id,
            actor_user_id=actor_user_id,
            sales_doc_id=doc.id,
            document_number=doc.document_number,
            entry_date=doc.document_date,
            customer_id=doc.customer_id,
            subtotal_net=net_revenue,
            tax_total=doc.tax_total,
            grand_total=doc.grand_total,
            paid_amount=doc.paid_amount,
            cogs_total=round_money(cogs_total),
            payment_method=doc.payment_method,
        )

    _persist_snapshot(
        session,
        tenant_id=doc.tenant_id,
        document_type="sales_document",
        document_title=doc.document_type.replace("_", " ").upper(),
        document_id=doc.id,
        document_number=doc.document_number,
        document_date=doc.document_date,
        doc_status=doc.status,
        customer=cust,
        items=snap_items,
        subtotal=doc.subtotal,
        discount_total=doc.discount_total,
        tax_total=doc.tax_total,
        grand_total=doc.grand_total,
        paid_amount=doc.paid_amount,
        balance_due=doc.balance_due,
        notes=doc.notes,
        actor_user_id=actor_user_id,
    )


def create_sales_document(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: SalesDocumentCreate,
) -> SalesDocumentOut:
    if payload.idempotency_key:
        existing = session.execute(
            select(SalesDocument).where(
                SalesDocument.tenant_id == tenant_id,
                SalesDocument.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return _assemble_sales_doc(session, existing)

    cust = session.get(Customer, payload.customer_id)
    if cust is None or cust.tenant_id != tenant_id:
        raise AppError(code="CUSTOMER_NOT_FOUND", message="Customer not found.", status_code=404)

    prefix_map = {
        "sales_invoice": "SAL",
        "sales_order": "SO",
        "proforma_invoice": "PRO",
        "delivery_note": "DN",
    }
    doc_num = next_document_number(
        session,
        tenant_id=tenant_id,
        doc_type=payload.document_type,
        prefix=prefix_map[payload.document_type],
    )
    doc = SalesDocument(
        tenant_id=tenant_id,
        document_number=doc_num,
        document_type=payload.document_type,
        customer_id=cust.id,
        warehouse_id=payload.warehouse_id,
        order_id=payload.order_id,
        document_date=payload.document_date or date.today(),
        tax_inclusive=payload.tax_inclusive,
        is_credit_sale=payload.is_credit_sale,
        payment_method=payload.payment_method,
        idempotency_key=payload.idempotency_key,
        notes=payload.notes,
        status="draft",
        created_by=actor_user_id,
    )
    session.add(doc)
    session.flush()

    subtotal = disc_tot = tax_tot = grand_tot = ZERO
    for line in payload.items:
        prod, var, name_s, sku_s, price, disc, rate, tax, total = _resolve_line(
            session, tenant_id=tenant_id, line=line, tax_inclusive=payload.tax_inclusive
        )
        qty = round_money(line.quantity)
        subtotal += round_money(qty * price)
        disc_tot += disc
        tax_tot += tax
        grand_tot += total
        session.add(
            SalesDocumentItem(
                tenant_id=tenant_id,
                sales_document_id=doc.id,
                product_id=prod.id,
                variant_id=var.id if var else None,
                product_name_snapshot=name_s,
                sku_snapshot=sku_s,
                quantity=qty,
                unit_price=price,
                discount_amount=disc,
                tax_rate=rate,
                tax_amount=tax,
                line_total=total,
            )
        )

    doc.subtotal = round_money(subtotal)
    doc.discount_total = round_money(disc_tot)
    doc.tax_total = round_money(tax_tot)
    doc.grand_total = round_money(grand_tot)
    paid = round_money(min(payload.paid_amount, doc.grand_total))
    doc.paid_amount = paid
    doc.balance_due = round_money(doc.grand_total - paid)
    session.flush()

    if paid > ZERO:
        session.add(
            PartyPayment(
                tenant_id=tenant_id,
                party_type="customer",
                party_id=cust.id,
                direction="inbound",
                reference_type="sales_document",
                reference_id=doc.id,
                amount=paid,
                payment_method=doc.payment_method,
                payment_date=doc.document_date,
                notes=f"Initial payment on {doc.document_number}",
                recorded_by=actor_user_id,
            )
        )

    if payload.confirm_immediately:
        _confirm_sales_doc_internal(session, doc, actor_user_id=actor_user_id)

    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="sale.created",
        resource_type="sales_document",
        resource_id=str(doc.id),
        metadata={"grand_total": str(doc.grand_total), "status": doc.status},
    )
    out = _assemble_sales_doc(session, doc)
    session.commit()
    return out


def confirm_sales_document(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    sales_id: uuid.UUID,
) -> SalesDocumentOut:
    doc = session.execute(
        select(SalesDocument)
        .where(SalesDocument.id == sales_id, SalesDocument.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(code="SALE_NOT_FOUND", message="Sales document not found.", status_code=404)
    if doc.status != "draft":
        raise AppError(
            code="SALE_NOT_DRAFT",
            message=f"Sales document cannot be confirmed from status '{doc.status}'.",
            status_code=409,
        )
    _confirm_sales_doc_internal(session, doc, actor_user_id=actor_user_id)
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="sale.confirmed",
        resource_type="sales_document",
        resource_id=str(doc.id),
    )
    out = _assemble_sales_doc(session, doc)
    session.commit()
    return out


def cancel_sales_document(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    sales_id: uuid.UUID,
) -> SalesDocumentOut:
    doc = session.execute(
        select(SalesDocument)
        .where(SalesDocument.id == sales_id, SalesDocument.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(code="SALE_NOT_FOUND", message="Sales document not found.", status_code=404)
    if doc.status == "cancelled":
        return _assemble_sales_doc(session, doc)

    # Reverse dispatched stock with compensating immutable ledger movements!
    if doc.confirmed_at is not None and doc.warehouse_id is not None:
        items = (
            session.execute(
                select(SalesDocumentItem).where(SalesDocumentItem.sales_document_id == doc.id)
            )
            .scalars()
            .all()
        )
        for item in items:
            remaining = round_money(item.quantity - item.returned_qty)
            if remaining <= ZERO:
                continue
            prod = session.get(Product, item.product_id)
            if prod is not None and prod.track_inventory:
                record_stock_movement(
                    session,
                    tenant_id=tenant_id,
                    warehouse_id=doc.warehouse_id,
                    product=prod,
                    variant_id=item.variant_id,
                    movement_type="customer_return",
                    quantity_delta=remaining,
                    unit_cost=item.unit_cost_snapshot or prod.purchase_price,
                    reference_type="sales_cancellation",
                    reference_id=str(doc.id),
                    idempotency_key=f"sale-cancel:{doc.id}:{item.id}",
                    notes=f"Reversal for cancelled {doc.document_number}",
                    performed_by=actor_user_id,
                )

    doc.status = "cancelled"
    doc.balance_due = ZERO
    doc.cancelled_at = _utc_now()
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="sale.cancelled",
        resource_type="sales_document",
        resource_id=str(doc.id),
    )
    out = _assemble_sales_doc(session, doc)
    session.commit()
    return out


def create_sales_return(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    sales_id: uuid.UUID,
    payload: SalesReturnCreate,
) -> SalesReturnOut:
    doc = session.execute(
        select(SalesDocument)
        .where(SalesDocument.id == sales_id, SalesDocument.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(code="SALE_NOT_FOUND", message="Sales document not found.", status_code=404)
    if doc.status in ("draft", "cancelled"):
        raise AppError(
            code="RETURN_NOT_ALLOWED",
            message=f"Cannot record return for sale in status '{doc.status}'.",
            status_code=409,
        )

    wh_id = (
        payload.warehouse_id or doc.warehouse_id or ensure_default_warehouse(session, tenant_id).id
    )
    ret_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="sales_return", prefix="SR"
    )
    sret = SalesReturn(
        tenant_id=tenant_id,
        return_number=ret_num,
        sales_document_id=doc.id,
        customer_id=doc.customer_id,
        warehouse_id=wh_id,
        reason=payload.reason,
        created_by=actor_user_id,
    )
    session.add(sret)
    session.flush()

    total_refund = ZERO
    total_tax = ZERO
    for line in payload.items:
        sitem = session.execute(
            select(SalesDocumentItem)
            .where(
                SalesDocumentItem.id == line.sales_item_id,
                SalesDocumentItem.sales_document_id == doc.id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if sitem is None:
            raise AppError(
                code="SALE_ITEM_NOT_FOUND", message="Sales line item not found.", status_code=404
            )
        returnable = round_money(sitem.quantity - sitem.returned_qty)
        req_qty = round_money(line.quantity)
        if req_qty > returnable:
            raise AppError(
                code="RETURN_QTY_EXCEEDED",
                message=f"Cannot return {req_qty}; only {returnable} remaining returnable.",
                status_code=409,
            )
        ratio = req_qty / sitem.quantity
        refund = round_money(sitem.line_total * ratio)
        line_tax = round_money(sitem.tax_amount * ratio)
        sitem.returned_qty = round_money(sitem.returned_qty + req_qty)
        total_refund += refund
        total_tax += line_tax

        session.add(
            SalesReturnItem(
                tenant_id=tenant_id,
                sales_return_id=sret.id,
                sales_item_id=sitem.id,
                product_id=sitem.product_id,
                variant_id=sitem.variant_id,
                quantity=req_qty,
                refund_amount=refund,
            )
        )
        prod = session.get(Product, sitem.product_id)
        if prod is not None and prod.track_inventory:
            record_stock_movement(
                session,
                tenant_id=tenant_id,
                warehouse_id=wh_id,
                product=prod,
                variant_id=sitem.variant_id,
                movement_type="customer_return",
                quantity_delta=req_qty,
                unit_cost=sitem.unit_cost_snapshot or prod.purchase_price,
                reference_type="sales_return",
                reference_id=str(sret.id),
                notes=f"Return {ret_num} against {doc.document_number}",
                performed_by=actor_user_id,
            )

    sret.total_refund_amount = round_money(total_refund)
    sret.tax_total = round_money(total_tax)
    doc.balance_due = round_money(max(ZERO, doc.balance_due - sret.total_refund_amount))
    session.flush()
    from app.accounting.service import post_sale_return_journal

    post_sale_return_journal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        return_id=sret.id,
        return_number=ret_num,
        entry_date=date.today(),
        customer_id=doc.customer_id,
        refund_total=sret.total_refund_amount,
        tax_total=sret.tax_total,
    )
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="sale.returned",
        resource_type="sales_return",
        resource_id=str(sret.id),
    )
    session.refresh(sret)
    out = SalesReturnOut.model_validate(sret)
    session.commit()
    return out


def record_customer_payment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    sales_id: uuid.UUID,
    payload: RecordPaymentRequest,
) -> SalesDocumentOut:
    doc = session.execute(
        select(SalesDocument)
        .where(SalesDocument.id == sales_id, SalesDocument.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(code="SALE_NOT_FOUND", message="Sales document not found.", status_code=404)
    if doc.status == "cancelled":
        raise AppError(
            code="SALE_CANCELLED", message="Cannot pay a cancelled sale.", status_code=409
        )
    amt = round_money(payload.amount)
    if amt > doc.balance_due:
        raise AppError(
            code="OVERPAYMENT_REJECTED",
            message=f"Payment {amt} exceeds remaining balance {doc.balance_due}.",
            status_code=400,
        )
    doc.paid_amount = round_money(doc.paid_amount + amt)
    doc.balance_due = round_money(doc.grand_total - doc.paid_amount)
    if doc.confirmed_at is not None:
        doc.status = "paid" if doc.balance_due <= ZERO else "partially_paid"
    session.add(
        PartyPayment(
            tenant_id=tenant_id,
            party_type="customer",
            party_id=doc.customer_id,
            direction="inbound",
            reference_type="sales_document",
            reference_id=doc.id,
            amount=amt,
            payment_method=payload.payment_method,
            payment_date=payload.payment_date or date.today(),
            notes=payload.notes,
            recorded_by=actor_user_id,
        )
    )
    out = _assemble_sales_doc(session, doc)
    session.commit()
    return out


def list_sales_documents(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    document_type: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[SalesDocumentOut], int]:
    stmt = select(SalesDocument).where(SalesDocument.tenant_id == tenant_id)
    if document_type:
        stmt = stmt.where(SalesDocument.document_type == document_type)
    total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(SalesDocument.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return [_assemble_sales_doc(session, d) for d in rows], total


def get_sales_document(
    session: Session, tenant_id: uuid.UUID, sales_id: uuid.UUID
) -> SalesDocumentOut:
    doc = session.get(SalesDocument, sales_id)
    if doc is None or doc.tenant_id != tenant_id:
        raise AppError(code="SALE_NOT_FOUND", message="Sales document not found.", status_code=404)
    return _assemble_sales_doc(session, doc)


def render_document_pdf_bytes(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    document_type: str,
    document_id: uuid.UUID,
    storage: ObjectStorageBackend | None = None,
) -> tuple[bytes, str]:
    snap = (
        session.execute(
            select(BusinessDocumentSnapshot)
            .where(
                BusinessDocumentSnapshot.tenant_id == tenant_id,
                BusinessDocumentSnapshot.document_type == document_type,
                BusinessDocumentSnapshot.document_id == document_id,
            )
            .order_by(BusinessDocumentSnapshot.created_at.desc())
        )
        .scalars()
        .first()
    )
    if snap is None:
        raise AppError(
            code="DOCUMENT_SNAPSHOT_NOT_FOUND",
            message="Document snapshot not yet generated.",
            status_code=404,
        )
    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == tenant_id, BusinessLogo.is_active.is_(True)
        )
    ).scalar_one_or_none()
    pdf_bytes = render_business_document_pdf(
        snapshot=snap.snapshot_json,
        tenant_id=tenant_id,
        storage_key_for_logo=logo.storage_key if logo else None,
        storage=storage,
    )
    return pdf_bytes, f"{snap.document_number}.pdf"
