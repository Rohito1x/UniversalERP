"""Phase 11 REST APIs: /api/v1/scm/* and strictly scoped /api/v1/supplier-portal/*."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import has_erp_permission
from app.core.exceptions import AppError
from app.database.session import get_db
from app.purchases.models import PurchaseDocument
from app.reports.service import export_rows_csv
from app.scm import service as scm_svc
from app.scm.models import (
    ScmInventoryBatch,
    ScmInvoiceMatch,
    ScmPurchaseRequisition,
    ScmQualityInspection,
    ScmReplenishmentRule,
    ScmRfq,
    ScmShipment,
    ScmSupplierPerformanceReview,
    ScmSupplierPortalAccount,
    ScmSupplierProfile,
    ScmSupplierQuotation,
)
from app.tenants.service import resolve_authorized_tenant

router = APIRouter(prefix="/scm", tags=["Supply Chain & Procurement"])
portal_router = APIRouter(prefix="/supplier-portal", tags=["Supplier Portal"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> tuple[uuid.UUID, str]:
    tenant, membership = resolve_authorized_tenant(
        db, user_id=auth.user.id, tenant_id=require_active_tenant_id(auth)
    )
    if not has_erp_permission(membership.membership_role, perm):
        raise AppError(
            code="PERMISSION_DENIED",
            message=f"Role '{membership.membership_role}' lacks permission '{perm}'.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return tenant.id, membership.membership_role


def _resolve_supplier_portal(
    db: Session, auth: AuthenticatedContext
) -> tuple[uuid.UUID, uuid.UUID]:
    tid, _ = _auth(db, auth, "supplier_portal:access")
    acct = db.execute(
        select(ScmSupplierPortalAccount).where(
            ScmSupplierPortalAccount.tenant_id == tid,
            ScmSupplierPortalAccount.portal_user_id == auth.user.id,
            ScmSupplierPortalAccount.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if acct is None:
        raise AppError(
            code="SUPPLIER_PORTAL_UNLINKED",
            message="User is not linked to an active supplier portal account.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return tid, acct.supplier_id


# Dashboard
@router.get("/dashboard")
def scm_dashboard(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:read")
    return scm_svc.get_scm_dashboard(db, tid)


# Suppliers (banking guarded by scm:banking_read!)
@router.put("/suppliers/{supplier_id}/profile")
def put_supplier_profile(
    supplier_id: uuid.UUID,
    payload: scm_svc.SupplierProfileUpsert,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:write")
    prof = scm_svc.upsert_supplier_profile(
        db, tenant_id=tid, actor_user_id=auth.user.id, supplier_id=supplier_id, payload=payload
    )
    return {"id": str(prof.id), "verification_status": prof.verification_status}


@router.get("/suppliers/{supplier_id}/profile")
def get_supplier_profile(
    supplier_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, role = _auth(db, auth, "scm:read")
    prof = db.execute(
        select(ScmSupplierProfile).where(
            ScmSupplierProfile.tenant_id == tid, ScmSupplierProfile.supplier_id == supplier_id
        )
    ).scalar_one_or_none()
    if prof is None:
        return {"supplier_id": str(supplier_id), "verification_status": "pending"}
    can_bank = has_erp_permission(role, "scm:banking_read")
    return {
        "supplier_id": str(prof.supplier_id),
        "category": prof.category,
        "currency": prof.currency,
        "verification_status": prof.verification_status,
        "bank_name": prof.bank_name if can_bank else None,
        "bank_account_no": prof.bank_account_no if can_bank else None,
    }


@router.post("/supplier-reviews", status_code=status.HTTP_201_CREATED)
def post_perf_review(
    payload: scm_svc.PerfReviewCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:write")
    r = scm_svc.create_performance_review(
        db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload
    )
    return {"id": str(r.id), "overall_rating": str(r.overall_rating)}


@router.get("/supplier-reviews")
def list_perf_reviews(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "scm:read")
    rows = (
        db.execute(
            select(ScmSupplierPerformanceReview).where(
                ScmSupplierPerformanceReview.tenant_id == tid
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(r.id),
            "supplier_id": str(r.supplier_id),
            "overall_rating": str(r.overall_rating),
            "on_time_delivery_percent": str(r.on_time_delivery_percent),
        }
        for r in rows
    ]


# Requisitions & RFQ
@router.get("/requisitions")
def list_requisitions(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "scm:read")
    rows = (
        db.execute(
            select(ScmPurchaseRequisition)
            .where(ScmPurchaseRequisition.tenant_id == tid)
            .order_by(ScmPurchaseRequisition.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(r.id),
            "requisition_number": r.requisition_number,
            "priority": r.priority,
            "estimated_total": str(r.estimated_total),
            "status": r.status,
        }
        for r in rows
    ]


@router.post("/requisitions", status_code=status.HTTP_201_CREATED)
def post_requisition(
    payload: scm_svc.RequisitionCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:write")
    pr = scm_svc.create_requisition(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(pr.id), "requisition_number": pr.requisition_number, "status": pr.status}


@router.get("/rfqs")
def list_rfqs(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "scm:read")
    rows = db.execute(select(ScmRfq).where(ScmRfq.tenant_id == tid)).scalars().all()
    return [
        {"id": str(r.id), "rfq_number": r.rfq_number, "title": r.title, "status": r.status}
        for r in rows
    ]


@router.post("/rfqs", status_code=status.HTTP_201_CREATED)
def post_rfq(
    payload: scm_svc.RfqCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:write")
    rfq = scm_svc.create_rfq(db, tenant_id=tid, payload=payload)
    return {"id": str(rfq.id), "rfq_number": rfq.rfq_number}


@router.post("/rfqs/quotations", status_code=status.HTTP_201_CREATED)
def post_supplier_quote(
    payload: scm_svc.SupplierQuoteCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:write")
    q = scm_svc.submit_supplier_quotation(db, tenant_id=tid, payload=payload)
    return {"id": str(q.id), "total_amount": str(q.total_amount), "delivery_days": q.delivery_days}


@router.get("/rfqs/{rfq_id}/compare")
def compare_rfq_quotes(
    rfq_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "scm:read")
    rows = (
        db.execute(
            select(ScmSupplierQuotation)
            .where(ScmSupplierQuotation.tenant_id == tid, ScmSupplierQuotation.rfq_id == rfq_id)
            .order_by(ScmSupplierQuotation.total_amount.asc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(q.id),
            "supplier_id": str(q.supplier_id),
            "total_amount": str(q.total_amount),
            "delivery_days": q.delivery_days,
            "payment_terms": q.payment_terms,
        }
        for q in rows
    ]


# Quality Inspection
@router.get("/qc")
def list_qc(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "scm:read")
    rows = (
        db.execute(select(ScmQualityInspection).where(ScmQualityInspection.tenant_id == tid))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(r.id),
            "goods_receipt_id": str(r.goods_receipt_id),
            "status": r.status,
            "accepted_qty": str(r.accepted_qty),
            "rejected_qty": str(r.rejected_qty),
        }
        for r in rows
    ]


@router.post("/qc", status_code=status.HTTP_201_CREATED)
def post_qc(
    payload: scm_svc.QcCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:qc")
    qc = scm_svc.record_quality_inspection(
        db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload
    )
    return {"id": str(qc.id), "status": qc.status}


# Warehouse Zones, Replenishment, Batches, Serials & Counts
@router.post("/zones", status_code=status.HTTP_201_CREATED)
def post_zone(
    payload: scm_svc.ZoneCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:warehouse")
    z = scm_svc.create_warehouse_zone(db, tenant_id=tid, payload=payload)
    return {"id": str(z.id), "code": z.code}


@router.post("/replenishment-rules", status_code=status.HTTP_201_CREATED)
def post_repl_rule(
    payload: scm_svc.ReplRuleCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:warehouse")
    r = ScmReplenishmentRule(tenant_id=tid, **payload.model_dump())
    db.add(r)
    db.flush()
    db.refresh(r)
    db.commit()
    return {"id": str(r.id)}


@router.get("/replenishment/recommendations")
def get_repl_recs(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "scm:read")
    return scm_svc.get_replenishment_recommendations(db, tid)


@router.get("/batches")
def list_batches(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "scm:read")
    rows = (
        db.execute(select(ScmInventoryBatch).where(ScmInventoryBatch.tenant_id == tid))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(b.id),
            "batch_number": b.batch_number,
            "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
            "quantity_on_hand": str(b.quantity_on_hand),
        }
        for b in rows
    ]


@router.post("/batches", status_code=status.HTTP_201_CREATED)
def post_batch(
    payload: scm_svc.BatchCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:warehouse")
    b = scm_svc.create_batch(db, tenant_id=tid, payload=payload)
    return {"id": str(b.id), "batch_number": b.batch_number}


@router.post("/serials", status_code=status.HTTP_201_CREATED)
def post_serial(
    payload: scm_svc.SerialCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:warehouse")
    sr = scm_svc.create_serial(db, tenant_id=tid, payload=payload)
    return {"id": str(sr.id), "serial_number": sr.serial_number}


@router.post("/counts", status_code=status.HTTP_201_CREATED)
def post_count(
    payload: scm_svc.CountCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:adjust")
    cs, item = scm_svc.create_count_session_with_item(db, tenant_id=tid, payload=payload)
    return {"session_id": str(cs.id), "variance_qty": str(item.variance_qty)}


# Landed Costs & Logistics
@router.post("/landed-costs", status_code=status.HTTP_201_CREATED)
def post_landed_cost(
    payload: scm_svc.LandedCostCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:approve")
    lc = scm_svc.record_landed_cost(db, tenant_id=tid, payload=payload)
    return {"id": str(lc.id), "total_amount": str(lc.total_amount)}


@router.get("/shipments")
def list_shipments(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "scm:read")
    rows = db.execute(select(ScmShipment).where(ScmShipment.tenant_id == tid)).scalars().all()
    return [
        {
            "id": str(s.id),
            "shipment_number": s.shipment_number,
            "origin": s.origin,
            "destination": s.destination,
            "status": s.status,
            "tracking_status": s.tracking_status,
        }
        for s in rows
    ]


@router.post("/shipments", status_code=status.HTTP_201_CREATED)
def post_shipment(
    payload: scm_svc.ShipmentCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:logistics")
    sh = scm_svc.create_shipment(db, tenant_id=tid, payload=payload)
    return {
        "id": str(sh.id),
        "shipment_number": sh.shipment_number,
        "tracking_status": sh.tracking_status,
    }


# Three-Way Matching & CSV Export
@router.post("/three-way-match", status_code=status.HTTP_201_CREATED)
def post_three_way_match(
    payload: scm_svc.ThreeWayMatchIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "scm:match")
    m = scm_svc.perform_three_way_match(
        db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload
    )
    return {
        "id": str(m.id),
        "match_status": m.match_status,
        "price_variance": str(m.price_variance),
    }


@router.get("/three-way-match")
def list_three_way_matches(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "scm:read")
    rows = (
        db.execute(select(ScmInvoiceMatch).where(ScmInvoiceMatch.tenant_id == tid)).scalars().all()
    )
    return [
        {
            "id": str(m.id),
            "po_total": str(m.po_total),
            "invoice_total": str(m.invoice_total),
            "match_status": m.match_status,
        }
        for m in rows
    ]


@router.get("/reports/requisitions-export")
def export_reqs_csv(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid, _ = _auth(db, auth, "scm:reports_export")
    rows = (
        db.execute(select(ScmPurchaseRequisition).where(ScmPurchaseRequisition.tenant_id == tid))
        .scalars()
        .all()
    )
    data = export_rows_csv(
        ["requisition_number", "priority", "estimated_total", "status"],
        [[r.requisition_number, r.priority, str(r.estimated_total), r.status] for r in rows],
    )
    return Response(
        content=data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="requisitions.csv"'},
    )


# ---------------------------------------------------------------------------
# Strictly Isolated Supplier Portal
# ---------------------------------------------------------------------------


@portal_router.get("/purchase-orders")
def portal_list_pos(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, supp_id = _resolve_supplier_portal(db, auth)
    rows = (
        db.execute(
            select(PurchaseDocument).where(
                PurchaseDocument.tenant_id == tid,
                PurchaseDocument.supplier_id == supp_id,
                PurchaseDocument.document_type == "purchase_order",
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(po.id),
            "document_number": po.document_number,
            "document_date": po.document_date.isoformat(),
            "grand_total": str(po.grand_total),
            "status": po.status,
        }
        for po in rows
    ]
