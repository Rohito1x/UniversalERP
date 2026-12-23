"""Purchase documents, GRN partial receiving, returns, payments & PDF routes."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.crm.schemas import RecordPaymentRequest
from app.database.session import get_db
from app.inventory.schemas import PaginatedResponse
from app.purchases.schemas import (
    GoodsReceiptCreate,
    GoodsReceiptOut,
    PurchaseDocumentCreate,
    PurchaseDocumentOut,
    PurchaseReturnCreate,
    PurchaseReturnOut,
)
from app.purchases.service import (
    confirm_purchase_document,
    create_purchase_document,
    create_purchase_return,
    get_purchase_document,
    list_purchase_documents,
    receive_goods,
    record_supplier_payment,
)
from app.sales.service import render_document_pdf_bytes

router = APIRouter(prefix="/purchases", tags=["Purchases"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="purchases",
        permission=perm,
    )
    return tid


@router.get("", response_model=PaginatedResponse)
def get_all_purchases(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> PaginatedResponse:
    tid = _auth(db, auth, "purchases:read")
    items, total = list_purchase_documents(db, tenant_id=tid, page=page, page_size=page_size)
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=PurchaseDocumentOut, status_code=status.HTTP_201_CREATED)
def post_purchase(
    payload: PurchaseDocumentCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> PurchaseDocumentOut:
    tid = _auth(db, auth, "purchases:write")
    return create_purchase_document(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)


@router.get("/{purchase_id}", response_model=PurchaseDocumentOut)
def get_purchase(
    purchase_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> PurchaseDocumentOut:
    tid = _auth(db, auth, "purchases:read")
    return get_purchase_document(db, tid, purchase_id)


@router.post("/{purchase_id}/confirm", response_model=PurchaseDocumentOut)
def post_confirm_purchase(
    purchase_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> PurchaseDocumentOut:
    tid = _auth(db, auth, "purchases:confirm")
    return confirm_purchase_document(
        db, tenant_id=tid, actor_user_id=auth.user.id, purchase_id=purchase_id
    )


@router.post(
    "/{purchase_id}/receive",
    response_model=GoodsReceiptOut,
    status_code=status.HTTP_201_CREATED,
)
def post_receive_goods(
    purchase_id: uuid.UUID,
    payload: GoodsReceiptCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> GoodsReceiptOut:
    tid = _auth(db, auth, "purchases:receive")
    return receive_goods(
        db, tenant_id=tid, actor_user_id=auth.user.id, purchase_id=purchase_id, payload=payload
    )


@router.post(
    "/{purchase_id}/returns",
    response_model=PurchaseReturnOut,
    status_code=status.HTTP_201_CREATED,
)
def post_purchase_return(
    purchase_id: uuid.UUID,
    payload: PurchaseReturnCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> PurchaseReturnOut:
    tid = _auth(db, auth, "purchases:return")
    return create_purchase_return(
        db, tenant_id=tid, actor_user_id=auth.user.id, purchase_id=purchase_id, payload=payload
    )


@router.post("/{purchase_id}/payments", response_model=PurchaseDocumentOut)
def post_supplier_payment(
    purchase_id: uuid.UUID,
    payload: RecordPaymentRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> PurchaseDocumentOut:
    tid = _auth(db, auth, "purchases:write")
    return record_supplier_payment(
        db, tenant_id=tid, actor_user_id=auth.user.id, purchase_id=purchase_id, payload=payload
    )


@router.get("/{purchase_id}/pdf")
def get_purchase_pdf(
    purchase_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid = _auth(db, auth, "purchases:read")
    pdf, fname = render_document_pdf_bytes(
        db, tenant_id=tid, document_type="purchase_document", document_id=purchase_id
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{fname}"'},
    )
