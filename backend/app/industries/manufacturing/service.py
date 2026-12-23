"""Sub-phase 7E: Manufacturing BOMs, work orders, material issue, QC & FG receipt."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.core.sequences import next_document_number
from app.industries.manufacturing.models import (
    BillOfMaterials,
    BomItem,
    ProductionMaterial,
    ProductionOrder,
    ProductionOutput,
    QualityInspection,
)
from app.inventory.models import Product
from app.inventory.service import ensure_default_warehouse, record_stock_movement


class BomItemIn(BaseModel):
    raw_material_product_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)
    scrap_percent: Decimal = Field(default=Decimal("0"), ge=0, le=100)


class BomCreate(BaseModel):
    bom_code: str = Field(..., min_length=1, max_length=48)
    name: str = Field(..., min_length=1, max_length=160)
    finished_product_id: uuid.UUID
    output_qty: Decimal = Field(default=Decimal("1"), gt=0)
    items: list[BomItemIn] = Field(..., min_length=1)


class ProductionOrderCreate(BaseModel):
    bom_id: uuid.UUID
    warehouse_id: uuid.UUID | None = None
    planned_qty: Decimal = Field(..., gt=0)
    planned_date: date | None = None


class QcInspectionCreate(BaseModel):
    result: str = Field(..., pattern="^(pass|fail|conditional)$")
    notes: str | None = None


class CompleteProductionRequest(BaseModel):
    produced_qty: Decimal = Field(..., gt=0)
    scrap_qty: Decimal = Field(default=Decimal("0"), ge=0)


def create_bom(session: Session, *, tenant_id: uuid.UUID, payload: BomCreate) -> BillOfMaterials:
    fg = session.get(Product, payload.finished_product_id)
    if fg is None or fg.tenant_id != tenant_id:
        raise AppError(
            code="PRODUCT_NOT_FOUND", message="Finished product not found.", status_code=404
        )
    bom = BillOfMaterials(
        tenant_id=tenant_id,
        bom_code=payload.bom_code.strip().upper(),
        name=payload.name.strip(),
        finished_product_id=fg.id,
        output_qty=round_money(payload.output_qty),
    )
    session.add(bom)
    session.flush()
    for it in payload.items:
        rm = session.get(Product, it.raw_material_product_id)
        if rm is None or rm.tenant_id != tenant_id:
            raise AppError(
                code="PRODUCT_NOT_FOUND", message="Raw material not found.", status_code=404
            )
        session.add(
            BomItem(
                tenant_id=tenant_id,
                bom_id=bom.id,
                raw_material_product_id=rm.id,
                quantity=round_money(it.quantity),
                scrap_percent=round_money(it.scrap_percent),
            )
        )
    session.flush()
    session.refresh(bom)
    session.commit()
    return bom


def list_boms(session: Session, tenant_id: uuid.UUID) -> list[BillOfMaterials]:
    return list(
        session.execute(select(BillOfMaterials).where(BillOfMaterials.tenant_id == tenant_id))
        .scalars()
        .all()
    )


def create_production_order(
    session: Session, *, tenant_id: uuid.UUID, payload: ProductionOrderCreate
) -> ProductionOrder:
    bom = session.get(BillOfMaterials, payload.bom_id)
    if bom is None or bom.tenant_id != tenant_id:
        raise AppError(code="BOM_NOT_FOUND", message="BOM not found.", status_code=404)
    wh_id = payload.warehouse_id or ensure_default_warehouse(session, tenant_id).id
    onum = next_document_number(session, tenant_id=tenant_id, doc_type="work_order", prefix="WO")
    po = ProductionOrder(
        tenant_id=tenant_id,
        order_number=onum,
        bom_id=bom.id,
        warehouse_id=wh_id,
        planned_qty=round_money(payload.planned_qty),
        planned_date=payload.planned_date or date.today(),
        status="planned",
    )
    session.add(po)
    session.flush()

    factor = po.planned_qty / bom.output_qty
    b_items = session.execute(select(BomItem).where(BomItem.bom_id == bom.id)).scalars().all()
    for bi in b_items:
        scrap_mult = Decimal("1") + (bi.scrap_percent / Decimal("100"))
        req_qty = round_money(bi.quantity * factor * scrap_mult)
        session.add(
            ProductionMaterial(
                tenant_id=tenant_id,
                production_order_id=po.id,
                raw_material_product_id=bi.raw_material_product_id,
                required_qty=req_qty,
            )
        )
    session.flush()
    session.refresh(po)
    session.commit()
    return po


def issue_materials(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    order_id: uuid.UUID,
) -> ProductionOrder:
    po = session.execute(
        select(ProductionOrder)
        .where(ProductionOrder.id == order_id, ProductionOrder.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if po is None:
        raise AppError(
            code="WORK_ORDER_NOT_FOUND", message="Work order not found.", status_code=404
        )
    if po.status not in ("planned", "reserved"):
        raise AppError(
            code="INVALID_TRANSITION", message="Materials already issued.", status_code=409
        )

    wh_id = po.warehouse_id or ensure_default_warehouse(session, tenant_id).id
    mats = (
        session.execute(
            select(ProductionMaterial).where(ProductionMaterial.production_order_id == po.id)
        )
        .scalars()
        .all()
    )
    total_cost = ZERO
    for m in mats:
        prod = session.get(Product, m.raw_material_product_id)
        if prod is None:
            continue
        pending = round_money(m.required_qty - m.issued_qty)
        if pending <= ZERO:
            continue
        mov = record_stock_movement(
            session,
            tenant_id=tenant_id,
            warehouse_id=wh_id,
            product=prod,
            movement_type="adjustment_out",
            quantity_delta=-pending,
            reference_type="production_order",
            reference_id=str(po.id),
            idempotency_key=f"wo-issue:{po.id}:{m.id}",
            notes=f"Material issue for {po.order_number}",
            performed_by=actor_user_id,
        )
        m.issued_qty = round_money(m.issued_qty + pending)
        m.unit_cost = mov.unit_cost
        total_cost += round_money(pending * mov.unit_cost)
    po.actual_material_cost = round_money(total_cost)
    po.status = "in_progress"
    session.flush()
    session.refresh(po)
    session.commit()
    return po


def record_qc_inspection(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    order_id: uuid.UUID,
    payload: QcInspectionCreate,
) -> QualityInspection:
    po = session.get(ProductionOrder, order_id)
    if po is None or po.tenant_id != tenant_id:
        raise AppError(
            code="WORK_ORDER_NOT_FOUND", message="Work order not found.", status_code=404
        )
    qc = QualityInspection(
        tenant_id=tenant_id,
        production_order_id=po.id,
        inspector_user_id=actor_user_id,
        result=payload.result,
        notes=payload.notes,
    )
    session.add(qc)
    session.flush()
    session.refresh(qc)
    session.commit()
    return qc


def complete_production(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    order_id: uuid.UUID,
    payload: CompleteProductionRequest,
) -> ProductionOrder:
    po = session.execute(
        select(ProductionOrder)
        .where(ProductionOrder.id == order_id, ProductionOrder.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if po is None:
        raise AppError(
            code="WORK_ORDER_NOT_FOUND", message="Work order not found.", status_code=404
        )
    if po.status == "completed":
        return po
    bom = session.get(BillOfMaterials, po.bom_id)
    assert bom is not None
    fg = session.get(Product, bom.finished_product_id)
    assert fg is not None
    wh_id = po.warehouse_id or ensure_default_warehouse(session, tenant_id).id
    produced = round_money(payload.produced_qty)
    unit_cost = round_money(po.actual_material_cost / produced) if produced > ZERO else ZERO
    record_stock_movement(
        session,
        tenant_id=tenant_id,
        warehouse_id=wh_id,
        product=fg,
        movement_type="purchase_receipt",
        quantity_delta=produced,
        unit_cost=unit_cost,
        reference_type="production_output",
        reference_id=str(po.id),
        idempotency_key=f"wo-complete:{po.id}",
        notes=f"Finished goods receipt for {po.order_number}",
        performed_by=actor_user_id,
    )
    session.add(
        ProductionOutput(
            tenant_id=tenant_id,
            production_order_id=po.id,
            finished_product_id=fg.id,
            quantity_received=produced,
            unit_cost=unit_cost,
        )
    )
    po.produced_qty = produced
    po.scrap_qty = round_money(payload.scrap_qty)
    po.status = "completed"
    po.completed_at = datetime.now(tz=UTC)
    session.flush()
    session.refresh(po)
    session.commit()
    return po


def list_production_orders(session: Session, tenant_id: uuid.UUID) -> list[ProductionOrder]:
    return list(
        session.execute(
            select(ProductionOrder)
            .where(ProductionOrder.tenant_id == tenant_id)
            .order_by(ProductionOrder.created_at.desc())
        )
        .scalars()
        .all()
    )


def get_manufacturing_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    return {
        "total_boms": int(
            session.execute(
                select(func.count(BillOfMaterials.id)).where(BillOfMaterials.tenant_id == tenant_id)
            ).scalar_one()
        ),
        "active_work_orders": int(
            session.execute(
                select(func.count(ProductionOrder.id)).where(
                    ProductionOrder.tenant_id == tenant_id,
                    ProductionOrder.status.in_(("planned", "reserved", "in_progress")),
                )
            ).scalar_one()
        ),
        "completed_work_orders": int(
            session.execute(
                select(func.count(ProductionOrder.id)).where(
                    ProductionOrder.tenant_id == tenant_id,
                    ProductionOrder.status == "completed",
                )
            ).scalar_one()
        ),
    }
