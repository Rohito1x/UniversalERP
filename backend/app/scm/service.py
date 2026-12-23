"""Phase 11 Supply Chain Management services (11A-11G).

Reuses Phase 5 `suppliers`, `products`, `warehouses`, `inventory_balances`,
`purchase_documents`, `goods_receipts`, `stock_transfers`, Phase 6 `supplier_bills`,
and Phase 7H `vehicles`/`drivers`. Strict `Decimal` arithmetic everywhere.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounting.models import SupplierBill
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.core.sequences import next_document_number
from app.crm.models import Supplier
from app.inventory.models import InventoryBalance
from app.purchases.models import GoodsReceipt, PurchaseDocument
from app.scm.adapters import UnconfiguredLogisticsAdapter
from app.scm.models import (
    ScmAuditLog,
    ScmCountItem,
    ScmCountSession,
    ScmInventoryBatch,
    ScmInventorySerial,
    ScmInvoiceMatch,
    ScmLandedCost,
    ScmLandedCostAllocation,
    ScmPurchaseRequisition,
    ScmPurchaseRequisitionItem,
    ScmQualityInspection,
    ScmReplenishmentRule,
    ScmRfq,
    ScmRfqSupplier,
    ScmShipment,
    ScmShipmentEvent,
    ScmSupplierPerformanceReview,
    ScmSupplierProfile,
    ScmSupplierQuotation,
    ScmWarehouseZone,
)

# ---------------------------------------------------------------------------
# Pure Calculation Helpers (unit-testable)
# ---------------------------------------------------------------------------


def allocate_landed_costs(
    total_cost: Decimal, weights: list[Decimal], *, method: str = "value"
) -> list[Decimal]:
    """Allocate landed cost across lines using Decimal arithmetic with rounding remainder."""
    total = round_money(total_cost)
    if not weights:
        return []
    basis_sum = sum((Decimal(str(w)) for w in weights), ZERO)
    if basis_sum <= ZERO:
        share = round_money(total / Decimal(len(weights)))
        allocs = [share for _ in weights]
    else:
        allocs = [round_money((total * Decimal(str(w))) / basis_sum) for w in weights]
    diff = total - sum(allocs, ZERO)
    if diff != ZERO:
        allocs[-1] = round_money(allocs[-1] + diff)
    return allocs


def evaluate_three_way_match(
    *,
    po_total: Decimal,
    grn_total: Decimal | None,
    invoice_total: Decimal | None,
    tolerance: Decimal = Decimal("0.01"),
) -> tuple[str, Decimal]:
    """Evaluate 3-way match status between PO, GRN, and Supplier Invoice."""
    po = round_money(po_total)
    if grn_total is None:
        return "missing_receipt", ZERO
    if invoice_total is None:
        return "missing_invoice", ZERO
    grn = round_money(grn_total)
    inv = round_money(invoice_total)
    variance = round_money(inv - po)
    if abs(inv - po) <= tolerance and abs(grn - po) <= tolerance:
        return "exact_match", variance
    if grn < po - tolerance:
        return "quantity_variance", variance
    return "price_variance", variance


def compute_replenishment_qty(
    *,
    on_hand: Decimal,
    reserved: Decimal,
    incoming: Decimal,
    reorder_point: Decimal,
    safety_stock: Decimal,
    max_stock: Decimal,
    default_reorder_qty: Decimal,
) -> Decimal:
    """Return recommended reorder qty (never auto-orders without approval)."""
    net_available = on_hand - reserved + incoming
    if net_available > reorder_point + safety_stock:
        return ZERO
    if max_stock > net_available:
        return round_money(max_stock - net_available)
    return round_money(default_reorder_qty)


def compute_stockout_forecast(
    *, on_hand: Decimal, avg_daily_consumption: Decimal, as_of: date
) -> tuple[date | None, str]:
    """Transparent statistical stockout estimate (never guaranteed prediction)."""
    if avg_daily_consumption <= ZERO:
        return None, "low_confidence_no_consumption"
    days_left = int(on_hand / avg_daily_consumption)
    return as_of + timedelta(days=max(0, days_left)), "statistical_moving_average"


# ---------------------------------------------------------------------------
# Pydantic Schemas
# ---------------------------------------------------------------------------


class SupplierProfileUpsert(BaseModel):
    category: str | None = None
    website: str | None = None
    currency: str = "NPR"
    credit_limit: Decimal = Field(default=Decimal("0"), ge=0)
    bank_name: str | None = None
    bank_account_no: str | None = None
    verification_status: str = Field(default="pending", pattern="^(pending|verified|rejected)$")


class PerfReviewCreate(BaseModel):
    supplier_id: uuid.UUID
    review_date: date | None = None
    on_time_delivery_percent: Decimal = Field(default=Decimal("100"), ge=0, le=100)
    quality_score: Decimal = Field(default=Decimal("100"), ge=0, le=100)
    overall_rating: Decimal = Field(..., ge=1, le=5)
    notes: str | None = None


class ReqItemIn(BaseModel):
    product_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)
    estimated_unit_cost: Decimal = Field(..., ge=0)


class RequisitionCreate(BaseModel):
    department_id: uuid.UUID | None = None
    preferred_supplier_id: uuid.UUID | None = None
    required_by_date: date | None = None
    justification: str | None = None
    priority: str = Field(default="medium", pattern="^(low|medium|high|urgent)$")
    items: list[ReqItemIn] = Field(..., min_length=1)


class RfqCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    requisition_id: uuid.UUID | None = None
    supplier_ids: list[uuid.UUID] = Field(..., min_length=1)
    response_deadline: date | None = None


class SupplierQuoteCreate(BaseModel):
    rfq_id: uuid.UUID
    supplier_id: uuid.UUID
    total_amount: Decimal = Field(..., gt=0)
    delivery_days: int = Field(default=7, ge=0)
    payment_terms: str | None = None
    evaluation_notes: str | None = None


class QcCreate(BaseModel):
    goods_receipt_id: uuid.UUID
    accepted_qty: Decimal = Field(..., ge=0)
    rejected_qty: Decimal = Field(default=Decimal("0"), ge=0)
    damaged_qty: Decimal = Field(default=Decimal("0"), ge=0)
    rejection_reason: str | None = None
    status: str = Field(
        default="passed",
        pattern="^(pending|passed|failed|quarantined|exception_accepted)$",
    )


class ZoneCreate(BaseModel):
    warehouse_id: uuid.UUID
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    zone_type: str = "storage"


class ReplRuleCreate(BaseModel):
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    preferred_supplier_id: uuid.UUID | None = None
    min_stock: Decimal = Field(default=Decimal("0"), ge=0)
    max_stock: Decimal = Field(default=Decimal("0"), ge=0)
    reorder_point: Decimal = Field(default=Decimal("0"), ge=0)
    safety_stock: Decimal = Field(default=Decimal("0"), ge=0)
    reorder_qty: Decimal = Field(default=Decimal("0"), ge=0)
    lead_time_days: int = Field(default=7, ge=0)


class BatchCreate(BaseModel):
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    batch_number: str = Field(..., min_length=1, max_length=64)
    supplier_batch_ref: str | None = None
    manufacturing_date: date | None = None
    expiry_date: date | None = None
    quantity_on_hand: Decimal = Field(default=Decimal("0"), ge=0)


class SerialCreate(BaseModel):
    product_id: uuid.UUID
    batch_id: uuid.UUID | None = None
    serial_number: str = Field(..., min_length=1, max_length=80)
    warranty_until: date | None = None


class CountCreate(BaseModel):
    warehouse_id: uuid.UUID
    count_type: str = Field(default="cycle", pattern="^(full|cycle)$")
    is_blind: bool = False
    product_id: uuid.UUID
    counted_qty: Decimal = Field(..., ge=0)


class LandedCostLineIn(BaseModel):
    product_id: uuid.UUID
    weight: Decimal = Field(..., ge=0)


class LandedCostCreate(BaseModel):
    purchase_document_id: uuid.UUID
    cost_type: str = "freight"
    allocation_method: str = Field(
        default="value", pattern="^(quantity|value|weight|volume|manual)$"
    )
    total_amount: Decimal = Field(..., gt=0)
    lines: list[LandedCostLineIn] = Field(..., min_length=1)
    notes: str | None = None


class ShipmentCreate(BaseModel):
    supplier_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None
    driver_id: uuid.UUID | None = None
    origin: str = Field(..., min_length=2, max_length=160)
    destination: str = Field(..., min_length=2, max_length=160)
    transport_provider: str | None = None
    expected_arrival: date | None = None


class ThreeWayMatchIn(BaseModel):
    purchase_document_id: uuid.UUID
    goods_receipt_id: uuid.UUID | None = None
    supplier_bill_id: uuid.UUID | None = None


def _audit(
    session: Session,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        ScmAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
        )
    )


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


def get_scm_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    total_suppliers = (
        session.scalar(select(func.count(Supplier.id)).where(Supplier.tenant_id == tenant_id)) or 0
    )
    active_suppliers = (
        session.scalar(
            select(func.count(Supplier.id)).where(
                Supplier.tenant_id == tenant_id, Supplier.status == "active"
            )
        )
        or 0
    )
    pending_prs = (
        session.scalar(
            select(func.count(ScmPurchaseRequisition.id)).where(
                ScmPurchaseRequisition.tenant_id == tenant_id,
                ScmPurchaseRequisition.status.in_(("draft", "submitted", "under_review")),
            )
        )
        or 0
    )
    pending_pos = (
        session.scalar(
            select(func.count(PurchaseDocument.id)).where(
                PurchaseDocument.tenant_id == tenant_id,
                PurchaseDocument.document_type == "purchase_order",
                PurchaseDocument.status.in_(("draft", "confirmed", "partially_received")),
            )
        )
        or 0
    )
    inv_val = session.scalar(
        select(
            func.coalesce(
                func.sum(InventoryBalance.on_hand_qty * InventoryBalance.avg_unit_cost), 0
            )
        ).where(InventoryBalance.tenant_id == tenant_id)
    )
    outstanding_ap = session.scalar(
        select(func.coalesce(func.sum(SupplierBill.balance_due), 0)).where(
            SupplierBill.tenant_id == tenant_id, SupplierBill.status != "cancelled"
        )
    )
    expiring_soon = (
        session.scalar(
            select(func.count(ScmInventoryBatch.id)).where(
                ScmInventoryBatch.tenant_id == tenant_id,
                ScmInventoryBatch.expiry_date.is_not(None),
                ScmInventoryBatch.expiry_date <= date.today() + timedelta(days=30),
            )
        )
        or 0
    )
    active_shipments = (
        session.scalar(
            select(func.count(ScmShipment.id)).where(
                ScmShipment.tenant_id == tenant_id,
                ScmShipment.status.notin_(("delivered", "cancelled")),
            )
        )
        or 0
    )
    return {
        "total_suppliers": int(total_suppliers),
        "active_suppliers": int(active_suppliers),
        "pending_purchase_requests": int(pending_prs),
        "pending_purchase_orders": int(pending_pos),
        "total_inventory_value": str(round_money(Decimal(str(inv_val or 0)))),
        "outstanding_supplier_payments": str(round_money(Decimal(str(outstanding_ap or 0)))),
        "near_expiry_batches": int(expiring_soon),
        "active_shipments": int(active_shipments),
    }


# ---------------------------------------------------------------------------
# 11A: Supplier Profile (bank guarded by RBAC) & Performance
# ---------------------------------------------------------------------------


def upsert_supplier_profile(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    supplier_id: uuid.UUID,
    payload: SupplierProfileUpsert,
) -> ScmSupplierProfile:
    prof = session.execute(
        select(ScmSupplierProfile).where(
            ScmSupplierProfile.tenant_id == tenant_id,
            ScmSupplierProfile.supplier_id == supplier_id,
        )
    ).scalar_one_or_none()
    if prof is None:
        prof = ScmSupplierProfile(tenant_id=tenant_id, supplier_id=supplier_id)
        session.add(prof)
    prof.category = payload.category
    prof.website = payload.website
    prof.currency = payload.currency
    prof.credit_limit = round_money(payload.credit_limit)
    prof.bank_name = payload.bank_name
    prof.bank_account_no = payload.bank_account_no
    prof.verification_status = payload.verification_status
    _audit(
        session, tenant_id, actor_user_id, "supplier_profile.upserted", "supplier", str(supplier_id)
    )
    session.flush()
    session.refresh(prof)
    session.commit()
    return prof


def create_performance_review(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: PerfReviewCreate,
) -> ScmSupplierPerformanceReview:
    rev = ScmSupplierPerformanceReview(
        tenant_id=tenant_id,
        supplier_id=payload.supplier_id,
        review_date=payload.review_date or date.today(),
        on_time_delivery_percent=payload.on_time_delivery_percent,
        quality_score=payload.quality_score,
        overall_rating=payload.overall_rating,
        notes=payload.notes,
        reviewed_by=actor_user_id,
    )
    session.add(rev)
    session.flush()
    session.refresh(rev)
    session.commit()
    return rev


# ---------------------------------------------------------------------------
# 11B: Purchase Requisitions, RFQs & Quotations
# ---------------------------------------------------------------------------


def create_requisition(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: RequisitionCreate,
) -> ScmPurchaseRequisition:
    est_total = sum((round_money(i.quantity * i.estimated_unit_cost) for i in payload.items), ZERO)
    pr_num = next_document_number(session, tenant_id=tenant_id, doc_type="scm_pr", prefix="PRQ")
    pr = ScmPurchaseRequisition(
        tenant_id=tenant_id,
        requisition_number=pr_num,
        department_id=payload.department_id,
        preferred_supplier_id=payload.preferred_supplier_id,
        required_by_date=payload.required_by_date,
        justification=payload.justification,
        priority=payload.priority,
        estimated_total=round_money(est_total),
        status="submitted",
        requested_by=actor_user_id,
    )
    session.add(pr)
    session.flush()
    for item in payload.items:
        session.add(
            ScmPurchaseRequisitionItem(
                tenant_id=tenant_id,
                requisition_id=pr.id,
                product_id=item.product_id,
                quantity=item.quantity,
                estimated_unit_cost=round_money(item.estimated_unit_cost),
            )
        )
    _audit(session, tenant_id, actor_user_id, "requisition.created", "scm_pr", str(pr.id))
    session.refresh(pr)
    session.commit()
    return pr


def create_rfq(session: Session, *, tenant_id: uuid.UUID, payload: RfqCreate) -> ScmRfq:
    num = next_document_number(session, tenant_id=tenant_id, doc_type="scm_rfq", prefix="RFQ")
    rfq = ScmRfq(
        tenant_id=tenant_id,
        rfq_number=num,
        title=payload.title.strip(),
        requisition_id=payload.requisition_id,
        response_deadline=payload.response_deadline,
    )
    session.add(rfq)
    session.flush()
    for sid in payload.supplier_ids:
        session.add(ScmRfqSupplier(tenant_id=tenant_id, rfq_id=rfq.id, supplier_id=sid))
    session.flush()
    session.refresh(rfq)
    session.commit()
    return rfq


def submit_supplier_quotation(
    session: Session, *, tenant_id: uuid.UUID, payload: SupplierQuoteCreate
) -> ScmSupplierQuotation:
    q = ScmSupplierQuotation(
        tenant_id=tenant_id,
        rfq_id=payload.rfq_id,
        supplier_id=payload.supplier_id,
        total_amount=round_money(payload.total_amount),
        delivery_days=payload.delivery_days,
        payment_terms=payload.payment_terms,
        evaluation_notes=payload.evaluation_notes,
    )
    session.add(q)
    session.flush()
    session.refresh(q)
    session.commit()
    return q


# ---------------------------------------------------------------------------
# 11C: Quality Inspection
# ---------------------------------------------------------------------------


def record_quality_inspection(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: QcCreate,
) -> ScmQualityInspection:
    qc = ScmQualityInspection(
        tenant_id=tenant_id,
        goods_receipt_id=payload.goods_receipt_id,
        inspector_user_id=actor_user_id,
        accepted_qty=payload.accepted_qty,
        rejected_qty=payload.rejected_qty,
        damaged_qty=payload.damaged_qty,
        rejection_reason=payload.rejection_reason,
        status=payload.status,
    )
    session.add(qc)
    _audit(
        session,
        tenant_id,
        actor_user_id,
        "qc.recorded",
        "goods_receipt",
        str(payload.goods_receipt_id),
    )
    session.flush()
    session.refresh(qc)
    session.commit()
    return qc


# ---------------------------------------------------------------------------
# 11D: Zones, Replenishment, Batch/Serial, Count Sessions
# ---------------------------------------------------------------------------


def create_warehouse_zone(
    session: Session, *, tenant_id: uuid.UUID, payload: ZoneCreate
) -> ScmWarehouseZone:
    z = ScmWarehouseZone(
        tenant_id=tenant_id,
        warehouse_id=payload.warehouse_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        zone_type=payload.zone_type,
    )
    session.add(z)
    session.flush()
    session.refresh(z)
    session.commit()
    return z


def create_batch(
    session: Session, *, tenant_id: uuid.UUID, payload: BatchCreate
) -> ScmInventoryBatch:
    b = ScmInventoryBatch(tenant_id=tenant_id, **payload.model_dump())
    session.add(b)
    session.flush()
    session.refresh(b)
    session.commit()
    return b


def create_serial(
    session: Session, *, tenant_id: uuid.UUID, payload: SerialCreate
) -> ScmInventorySerial:
    sr = ScmInventorySerial(tenant_id=tenant_id, **payload.model_dump())
    session.add(sr)
    session.flush()
    session.refresh(sr)
    session.commit()
    return sr


def create_count_session_with_item(
    session: Session, *, tenant_id: uuid.UUID, payload: CountCreate
) -> tuple[ScmCountSession, ScmCountItem]:
    bal = session.execute(
        select(InventoryBalance.on_hand_qty).where(
            InventoryBalance.tenant_id == tenant_id,
            InventoryBalance.warehouse_id == payload.warehouse_id,
            InventoryBalance.product_id == payload.product_id,
        )
    ).scalar_one_or_none()
    sys_qty = Decimal(str(bal or 0))
    cs = ScmCountSession(
        tenant_id=tenant_id,
        warehouse_id=payload.warehouse_id,
        count_type=payload.count_type,
        is_blind=payload.is_blind,
    )
    session.add(cs)
    session.flush()
    item = ScmCountItem(
        tenant_id=tenant_id,
        session_id=cs.id,
        product_id=payload.product_id,
        system_qty=sys_qty,
        counted_qty=payload.counted_qty,
        variance_qty=round_money(payload.counted_qty - sys_qty),
    )
    session.add(item)
    session.flush()
    session.refresh(cs)
    session.refresh(item)
    session.commit()
    return cs, item


def get_replenishment_recommendations(
    session: Session, tenant_id: uuid.UUID
) -> list[dict[str, Any]]:
    rules = (
        session.execute(
            select(ScmReplenishmentRule).where(ScmReplenishmentRule.tenant_id == tenant_id)
        )
        .scalars()
        .all()
    )
    out: list[dict[str, Any]] = []
    for r in rules:
        bal = session.execute(
            select(InventoryBalance.on_hand_qty, InventoryBalance.reserved_qty).where(
                InventoryBalance.tenant_id == tenant_id,
                InventoryBalance.warehouse_id == r.warehouse_id,
                InventoryBalance.product_id == r.product_id,
            )
        ).first()
        on_hand = Decimal(str(bal[0])) if bal else ZERO
        reserved = Decimal(str(bal[1])) if bal else ZERO
        rec_qty = compute_replenishment_qty(
            on_hand=on_hand,
            reserved=reserved,
            incoming=ZERO,
            reorder_point=r.reorder_point,
            safety_stock=r.safety_stock,
            max_stock=r.max_stock,
            default_reorder_qty=r.reorder_qty,
        )
        if rec_qty > ZERO:
            out.append(
                {
                    "product_id": str(r.product_id),
                    "warehouse_id": str(r.warehouse_id),
                    "on_hand": str(on_hand),
                    "recommended_order_qty": str(rec_qty),
                }
            )
    return out


# ---------------------------------------------------------------------------
# 11E: Landed Costs & Logistics
# ---------------------------------------------------------------------------


def record_landed_cost(
    session: Session, *, tenant_id: uuid.UUID, payload: LandedCostCreate
) -> ScmLandedCost:
    lc = ScmLandedCost(
        tenant_id=tenant_id,
        purchase_document_id=payload.purchase_document_id,
        cost_type=payload.cost_type,
        allocation_method=payload.allocation_method,
        total_amount=round_money(payload.total_amount),
        notes=payload.notes,
    )
    session.add(lc)
    session.flush()
    allocs = allocate_landed_costs(
        payload.total_amount, [ln.weight for ln in payload.lines], method=payload.allocation_method
    )
    for ln, amt in zip(payload.lines, allocs, strict=True):
        session.add(
            ScmLandedCostAllocation(
                tenant_id=tenant_id,
                landed_cost_id=lc.id,
                product_id=ln.product_id,
                allocated_amount=amt,
            )
        )
    session.flush()
    session.refresh(lc)
    session.commit()
    return lc


def create_shipment(
    session: Session, *, tenant_id: uuid.UUID, payload: ShipmentCreate
) -> ScmShipment:
    num = next_document_number(session, tenant_id=tenant_id, doc_type="scm_ship", prefix="SHP")
    track = UnconfiguredLogisticsAdapter().get_tracking_status(shipment_number=num)
    ship = ScmShipment(
        tenant_id=tenant_id,
        shipment_number=num,
        supplier_id=payload.supplier_id,
        vehicle_id=payload.vehicle_id,
        driver_id=payload.driver_id,
        origin=payload.origin.strip(),
        destination=payload.destination.strip(),
        transport_provider=payload.transport_provider,
        tracking_status=track.status,
        expected_arrival=payload.expected_arrival,
        status="pending",
    )
    session.add(ship)
    session.flush()
    session.add(
        ScmShipmentEvent(
            tenant_id=tenant_id,
            shipment_id=ship.id,
            status="pending",
            notes="Shipment created.",
        )
    )
    session.refresh(ship)
    session.commit()
    return ship


# ---------------------------------------------------------------------------
# 11F: Three-Way Matching
# ---------------------------------------------------------------------------


def perform_three_way_match(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: ThreeWayMatchIn,
) -> ScmInvoiceMatch:
    po = session.get(PurchaseDocument, payload.purchase_document_id)
    if po is None or po.tenant_id != tenant_id:
        raise AppError(code="PO_NOT_FOUND", message="Purchase order not found.", status_code=404)

    grn_total: Decimal | None = None
    if payload.goods_receipt_id is not None:
        grn = session.get(GoodsReceipt, payload.goods_receipt_id)
        if grn is None or grn.tenant_id != tenant_id:
            raise AppError(
                code="GRN_NOT_FOUND", message="Goods receipt not found.", status_code=404
            )
        grn_total = po.grand_total  # Receipt recorded against PO

    inv_total: Decimal | None = None
    if payload.supplier_bill_id is not None:
        bill = session.get(SupplierBill, payload.supplier_bill_id)
        if bill is None or bill.tenant_id != tenant_id:
            raise AppError(
                code="SUPPLIER_BILL_NOT_FOUND", message="Supplier bill not found.", status_code=404
            )
        inv_total = bill.grand_total

    m_status, variance = evaluate_three_way_match(
        po_total=po.grand_total, grn_total=grn_total, invoice_total=inv_total
    )
    match = ScmInvoiceMatch(
        tenant_id=tenant_id,
        purchase_document_id=po.id,
        goods_receipt_id=payload.goods_receipt_id,
        supplier_bill_id=payload.supplier_bill_id,
        po_total=po.grand_total,
        grn_total=round_money(grn_total or ZERO),
        invoice_total=round_money(inv_total or ZERO),
        price_variance=variance,
        match_status=m_status,
    )
    session.add(match)
    _audit(
        session,
        tenant_id,
        actor_user_id,
        "three_way_match.performed",
        "purchase_document",
        str(po.id),
        {"status": m_status, "variance": str(variance)},
    )
    session.flush()
    session.refresh(match)
    session.commit()
    return match
