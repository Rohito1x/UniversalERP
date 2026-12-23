"""Purchase workflow: PO confirmation (no stock gain!), GRN partial receipt, returns & payments."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_tenant_event
from app.core.documents_models import BusinessDocumentSnapshot
from app.core.exceptions import AppError
from app.core.money import ZERO, calculate_line, round_money
from app.core.pdf_engine import build_business_header_snapshot
from app.core.sequences import next_document_number
from app.crm.models import PartyPayment, Supplier
from app.crm.schemas import RecordPaymentRequest
from app.inventory.models import Product, ProductVariant
from app.inventory.service import ensure_default_warehouse, record_stock_movement
from app.purchases.models import (
    GoodsReceipt,
    GoodsReceiptItem,
    PurchaseDocument,
    PurchaseDocumentItem,
    PurchaseReturn,
    PurchaseReturnItem,
)
from app.purchases.schemas import (
    GoodsReceiptCreate,
    GoodsReceiptOut,
    PurchaseDocumentCreate,
    PurchaseDocumentOut,
    PurchaseItemOut,
    PurchaseReturnCreate,
    PurchaseReturnOut,
)


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _assemble_purchase(session: Session, doc: PurchaseDocument) -> PurchaseDocumentOut:
    items = list(
        session.execute(
            select(PurchaseDocumentItem).where(PurchaseDocumentItem.purchase_document_id == doc.id)
        )
        .scalars()
        .all()
    )
    return PurchaseDocumentOut(
        id=doc.id,
        document_number=doc.document_number,
        document_type=doc.document_type,
        supplier_id=doc.supplier_id,
        warehouse_id=doc.warehouse_id,
        document_date=doc.document_date,
        tax_inclusive=doc.tax_inclusive,
        subtotal=doc.subtotal,
        discount_total=doc.discount_total,
        tax_total=doc.tax_total,
        grand_total=doc.grand_total,
        paid_amount=doc.paid_amount,
        balance_due=doc.balance_due,
        status=doc.status,
        notes=doc.notes,
        confirmed_at=doc.confirmed_at,
        created_at=doc.created_at,
        items=[PurchaseItemOut.model_validate(i) for i in items],
    )


def create_purchase_document(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: PurchaseDocumentCreate,
) -> PurchaseDocumentOut:
    if payload.idempotency_key:
        existing = session.execute(
            select(PurchaseDocument).where(
                PurchaseDocument.tenant_id == tenant_id,
                PurchaseDocument.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return _assemble_purchase(session, existing)

    supp = session.get(Supplier, payload.supplier_id)
    if supp is None or supp.tenant_id != tenant_id:
        raise AppError(code="SUPPLIER_NOT_FOUND", message="Supplier not found.", status_code=404)

    prefix_map = {
        "purchase_requisition": "PRQ",
        "purchase_order": "PO",
        "purchase_invoice": "PI",
    }
    doc_num = next_document_number(
        session,
        tenant_id=tenant_id,
        doc_type=payload.document_type,
        prefix=prefix_map[payload.document_type],
    )
    doc = PurchaseDocument(
        tenant_id=tenant_id,
        document_number=doc_num,
        document_type=payload.document_type,
        supplier_id=supp.id,
        warehouse_id=payload.warehouse_id,
        document_date=payload.document_date or date.today(),
        tax_inclusive=payload.tax_inclusive,
        idempotency_key=payload.idempotency_key,
        notes=payload.notes,
        status="draft",
        created_by=actor_user_id,
    )
    session.add(doc)
    session.flush()

    subtotal = disc_tot = tax_tot = grand_tot = ZERO
    snap_items: list[dict[str, Any]] = []
    for line in payload.items:
        prod = session.get(Product, line.product_id)
        if prod is None or prod.tenant_id != tenant_id:
            raise AppError(code="PRODUCT_NOT_FOUND", message="Product not found.", status_code=404)
        name_snap = prod.name
        sku_snap = prod.sku
        default_cost = prod.purchase_price
        if line.variant_id is not None:
            var = session.get(ProductVariant, line.variant_id)
            if var is None or var.tenant_id != tenant_id or var.product_id != prod.id:
                raise AppError(
                    code="VARIANT_NOT_FOUND", message="Variant not found.", status_code=404
                )
            name_snap = f"{prod.name} — {var.variant_name}"
            sku_snap = var.sku
            if var.purchase_price is not None:
                default_cost = var.purchase_price
        cost = line.unit_price if line.unit_price is not None else default_cost
        rate = line.tax_rate if line.tax_rate is not None else prod.tax_rate
        try:
            calc = calculate_line(
                quantity=line.quantity,
                unit_price=cost,
                discount_amount=line.discount_amount,
                tax_rate=rate,
                tax_inclusive=payload.tax_inclusive,
            )
        except ValueError as exc:
            raise AppError(
                code="INVALID_LINE_CALCULATION", message=str(exc), status_code=400
            ) from exc

        subtotal += round_money(calc.quantity * calc.unit_price)
        disc_tot += calc.discount_amount
        tax_tot += calc.tax_amount
        grand_tot += calc.line_total
        session.add(
            PurchaseDocumentItem(
                tenant_id=tenant_id,
                purchase_document_id=doc.id,
                product_id=prod.id,
                variant_id=line.variant_id,
                product_name_snapshot=name_snap,
                sku_snapshot=sku_snap,
                quantity=calc.quantity,
                unit_price=calc.unit_price,
                discount_amount=calc.discount_amount,
                tax_rate=calc.tax_rate,
                tax_amount=calc.tax_amount,
                line_total=calc.line_total,
            )
        )
        snap_items.append(
            {
                "name": name_snap,
                "sku": sku_snap,
                "quantity": str(calc.quantity),
                "unit_price": str(calc.unit_price),
                "discount_amount": str(calc.discount_amount),
                "tax_amount": str(calc.tax_amount),
                "line_total": str(calc.line_total),
            }
        )

    doc.subtotal = round_money(subtotal)
    doc.discount_total = round_money(disc_tot)
    doc.tax_total = round_money(tax_tot)
    doc.grand_total = round_money(grand_tot)
    doc.balance_due = doc.grand_total
    session.flush()

    biz = build_business_header_snapshot(session, tenant_id)
    session.add(
        BusinessDocumentSnapshot(
            tenant_id=tenant_id,
            document_type="purchase_document",
            document_id=doc.id,
            document_number=doc.document_number,
            snapshot_json={
                "document_type": "purchase_document",
                "document_title": doc.document_type.replace("_", " ").upper(),
                "document_number": doc.document_number,
                "document_date": doc.document_date.isoformat(),
                "status": doc.status,
                "business": biz,
                "party": {
                    "label": "Supplier",
                    "name": supp.business_name,
                    "address": supp.address,
                    "phone": supp.phone,
                    "email": supp.email,
                    "tax_id": supp.tax_identifier,
                },
                "items": snap_items,
                "totals": {
                    "subtotal": str(doc.subtotal),
                    "discount_total": str(doc.discount_total),
                    "tax_total": str(doc.tax_total),
                    "grand_total": str(doc.grand_total),
                    "paid_amount": str(doc.paid_amount),
                    "balance_due": str(doc.balance_due),
                },
                "notes": doc.notes,
            },
            created_by=actor_user_id,
        )
    )
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="purchase.created",
        resource_type="purchase_document",
        resource_id=str(doc.id),
    )
    out = _assemble_purchase(session, doc)
    session.commit()
    return out


def confirm_purchase_document(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, purchase_id: uuid.UUID
) -> PurchaseDocumentOut:
    """Confirm purchase order — deliberately does NOT increase inventory until GRN receipt!"""
    doc = session.execute(
        select(PurchaseDocument)
        .where(PurchaseDocument.id == purchase_id, PurchaseDocument.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(
            code="PURCHASE_NOT_FOUND", message="Purchase document not found.", status_code=404
        )
    if doc.status != "draft":
        raise AppError(
            code="INVALID_TRANSITION",
            message=f"Cannot confirm purchase in status '{doc.status}'.",
            status_code=409,
        )
    doc.status = "confirmed"
    doc.confirmed_at = _utc_now()
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="purchase.confirmed",
        resource_type="purchase_document",
        resource_id=str(doc.id),
    )
    out = _assemble_purchase(session, doc)
    session.commit()
    return out


def receive_goods(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    purchase_id: uuid.UUID,
    payload: GoodsReceiptCreate,
) -> GoodsReceiptOut:
    """Receive full or partial delivery via GRN, atomically posting purchase_receipt movements."""
    doc = session.execute(
        select(PurchaseDocument)
        .where(PurchaseDocument.id == purchase_id, PurchaseDocument.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(
            code="PURCHASE_NOT_FOUND", message="Purchase document not found.", status_code=404
        )
    if doc.status not in ("confirmed", "partially_received"):
        raise AppError(
            code="PURCHASE_NOT_RECEIVABLE",
            message=f"Confirm the purchase order before receiving goods (status: '{doc.status}').",
            status_code=409,
        )

    wh_id = (
        payload.warehouse_id or doc.warehouse_id or ensure_default_warehouse(session, tenant_id).id
    )
    grn_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="goods_receipt", prefix="GRN"
    )
    grn = GoodsReceipt(
        tenant_id=tenant_id,
        grn_number=grn_num,
        purchase_document_id=doc.id,
        warehouse_id=wh_id,
        notes=payload.notes,
        received_by=actor_user_id,
    )
    session.add(grn)
    session.flush()

    inv_receipt_value = ZERO
    for line in payload.items:
        pitem = session.execute(
            select(PurchaseDocumentItem)
            .where(
                PurchaseDocumentItem.id == line.purchase_item_id,
                PurchaseDocumentItem.purchase_document_id == doc.id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if pitem is None:
            raise AppError(
                code="PURCHASE_ITEM_NOT_FOUND",
                message="Purchase line item not found.",
                status_code=404,
            )
        pending = round_money(pitem.quantity - pitem.received_qty)
        rec_qty = round_money(line.quantity_received)
        if rec_qty > pending:
            raise AppError(
                code="OVER_RECEIPT_REJECTED",
                message=f"Cannot receive {rec_qty}; only {pending} remaining on line item.",
                status_code=409,
            )
        unit_cost = round_money(line.unit_cost if line.unit_cost is not None else pitem.unit_price)
        inv_receipt_value += round_money(rec_qty * unit_cost)
        pitem.received_qty = round_money(pitem.received_qty + rec_qty)
        session.add(
            GoodsReceiptItem(
                tenant_id=tenant_id,
                goods_receipt_id=grn.id,
                purchase_item_id=pitem.id,
                product_id=pitem.product_id,
                variant_id=pitem.variant_id,
                quantity_received=rec_qty,
                unit_cost=unit_cost,
            )
        )
        prod = session.get(Product, pitem.product_id)
        if prod is not None and prod.track_inventory:
            record_stock_movement(
                session,
                tenant_id=tenant_id,
                warehouse_id=wh_id,
                product=prod,
                variant_id=pitem.variant_id,
                movement_type="purchase_receipt",
                quantity_delta=rec_qty,
                unit_cost=unit_cost,
                reference_type="goods_receipt",
                reference_id=str(grn.id),
                notes=f"GRN {grn_num} for {doc.document_number}",
                performed_by=actor_user_id,
            )

    all_items = (
        session.execute(
            select(PurchaseDocumentItem).where(PurchaseDocumentItem.purchase_document_id == doc.id)
        )
        .scalars()
        .all()
    )
    doc.status = (
        "received" if all(i.received_qty >= i.quantity for i in all_items) else "partially_received"
    )
    session.flush()
    if inv_receipt_value > ZERO:
        from app.accounting.service import post_purchase_receipt_journal

        post_purchase_receipt_journal(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            grn_id=grn.id,
            grn_number=grn_num,
            entry_date=date.today(),
            supplier_id=doc.supplier_id,
            inventory_value=round_money(inv_receipt_value),
        )
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="purchase.received",
        resource_type="goods_receipt",
        resource_id=str(grn.id),
    )
    session.refresh(grn)
    out = GoodsReceiptOut.model_validate(grn)
    session.commit()
    return out


def create_purchase_return(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    purchase_id: uuid.UUID,
    payload: PurchaseReturnCreate,
) -> PurchaseReturnOut:
    doc = session.execute(
        select(PurchaseDocument)
        .where(PurchaseDocument.id == purchase_id, PurchaseDocument.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(
            code="PURCHASE_NOT_FOUND", message="Purchase document not found.", status_code=404
        )
    wh_id = (
        payload.warehouse_id or doc.warehouse_id or ensure_default_warehouse(session, tenant_id).id
    )
    ret_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="purchase_return", prefix="PRT"
    )
    pret = PurchaseReturn(
        tenant_id=tenant_id,
        return_number=ret_num,
        purchase_document_id=doc.id,
        supplier_id=doc.supplier_id,
        warehouse_id=wh_id,
        reason=payload.reason,
        created_by=actor_user_id,
    )
    session.add(pret)
    session.flush()
    total_amt = ZERO
    for line in payload.items:
        pitem = session.execute(
            select(PurchaseDocumentItem)
            .where(
                PurchaseDocumentItem.id == line.purchase_item_id,
                PurchaseDocumentItem.purchase_document_id == doc.id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if pitem is None:
            raise AppError(
                code="PURCHASE_ITEM_NOT_FOUND",
                message="Purchase line item not found.",
                status_code=404,
            )
        returnable = round_money(pitem.received_qty - pitem.returned_qty)
        qty = round_money(line.quantity)
        if qty > returnable:
            raise AppError(
                code="RETURN_QTY_EXCEEDED",
                message=f"Cannot return {qty}; only {returnable} received and returnable.",
                status_code=409,
            )
        pitem.returned_qty = round_money(pitem.returned_qty + qty)
        line_amt = round_money(qty * pitem.unit_price)
        total_amt += line_amt
        session.add(
            PurchaseReturnItem(
                tenant_id=tenant_id,
                purchase_return_id=pret.id,
                purchase_item_id=pitem.id,
                product_id=pitem.product_id,
                variant_id=pitem.variant_id,
                quantity=qty,
                unit_cost=pitem.unit_price,
            )
        )
        prod = session.get(Product, pitem.product_id)
        if prod is not None and prod.track_inventory:
            record_stock_movement(
                session,
                tenant_id=tenant_id,
                warehouse_id=wh_id,
                product=prod,
                variant_id=pitem.variant_id,
                movement_type="supplier_return",
                quantity_delta=-qty,
                reference_type="purchase_return",
                reference_id=str(pret.id),
                notes=f"Supplier return {ret_num}",
                performed_by=actor_user_id,
            )
    pret.total_amount = round_money(total_amt)
    doc.balance_due = round_money(max(ZERO, doc.balance_due - pret.total_amount))
    session.flush()
    if pret.total_amount > ZERO:
        from app.accounting.service import post_purchase_return_journal

        post_purchase_return_journal(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            return_id=pret.id,
            return_number=ret_num,
            entry_date=date.today(),
            supplier_id=doc.supplier_id,
            total_amount=pret.total_amount,
        )
    session.refresh(pret)
    out = PurchaseReturnOut.model_validate(pret)
    session.commit()
    return out


def record_supplier_payment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    purchase_id: uuid.UUID,
    payload: RecordPaymentRequest,
) -> PurchaseDocumentOut:
    doc = session.execute(
        select(PurchaseDocument)
        .where(PurchaseDocument.id == purchase_id, PurchaseDocument.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(
            code="PURCHASE_NOT_FOUND", message="Purchase document not found.", status_code=404
        )
    amt = round_money(payload.amount)
    if amt > doc.balance_due:
        raise AppError(
            code="OVERPAYMENT_REJECTED",
            message=f"Payment {amt} exceeds remaining payable {doc.balance_due}.",
            status_code=400,
        )
    doc.paid_amount = round_money(doc.paid_amount + amt)
    doc.balance_due = round_money(doc.balance_due - amt)
    session.add(
        PartyPayment(
            tenant_id=tenant_id,
            party_type="supplier",
            party_id=doc.supplier_id,
            direction="outbound",
            reference_type="purchase_document",
            reference_id=doc.id,
            amount=amt,
            payment_method=payload.payment_method,
            payment_date=payload.payment_date or date.today(),
            notes=payload.notes,
            recorded_by=actor_user_id,
        )
    )
    out = _assemble_purchase(session, doc)
    session.commit()
    return out


def list_purchase_documents(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[PurchaseDocumentOut], int]:
    stmt = select(PurchaseDocument).where(PurchaseDocument.tenant_id == tenant_id)
    total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(PurchaseDocument.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return [_assemble_purchase(session, d) for d in rows], total


def get_purchase_document(
    session: Session, tenant_id: uuid.UUID, purchase_id: uuid.UUID
) -> PurchaseDocumentOut:
    doc = session.get(PurchaseDocument, purchase_id)
    if doc is None or doc.tenant_id != tenant_id:
        raise AppError(
            code="PURCHASE_NOT_FOUND", message="Purchase document not found.", status_code=404
        )
    return _assemble_purchase(session, doc)
