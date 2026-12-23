"""Sales documents, quotations, orders, returns, payments & branded PDF routes."""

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
from app.sales.schemas import (
    OrderCreate,
    OrderOut,
    QuotationCreate,
    QuotationOut,
    SalesDocumentCreate,
    SalesDocumentOut,
    SalesReturnCreate,
    SalesReturnOut,
    UpdateStatusRequest,
)
from app.sales.service import (
    cancel_sales_document,
    confirm_sales_document,
    convert_quotation_to_order,
    create_order,
    create_quotation,
    create_sales_document,
    create_sales_return,
    get_quotation,
    get_sales_document,
    list_orders,
    list_quotations,
    list_sales_documents,
    record_customer_payment,
    render_document_pdf_bytes,
    update_order_status,
)

sales_router = APIRouter(prefix="/sales", tags=["Sales"])
quotes_router = APIRouter(prefix="/quotations", tags=["Quotations"])
orders_router = APIRouter(prefix="/orders", tags=["Orders"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="sales",
        permission=perm,
    )
    return tid


@sales_router.get("", response_model=PaginatedResponse)
def get_all_sales(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    document_type: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> PaginatedResponse:
    tid = _auth(db, auth, "sales:read")
    items, total = list_sales_documents(
        db, tenant_id=tid, document_type=document_type, page=page, page_size=page_size
    )
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@sales_router.post("", response_model=SalesDocumentOut, status_code=status.HTTP_201_CREATED)
def post_sale(
    payload: SalesDocumentCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SalesDocumentOut:
    tid = _auth(db, auth, "sales:write")
    return create_sales_document(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)


@sales_router.get("/{sales_id}", response_model=SalesDocumentOut)
def get_sale(
    sales_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SalesDocumentOut:
    tid = _auth(db, auth, "sales:read")
    return get_sales_document(db, tid, sales_id)


@sales_router.post("/{sales_id}/confirm", response_model=SalesDocumentOut)
def post_confirm_sale(
    sales_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SalesDocumentOut:
    tid = _auth(db, auth, "sales:confirm")
    return confirm_sales_document(db, tenant_id=tid, actor_user_id=auth.user.id, sales_id=sales_id)


@sales_router.post("/{sales_id}/cancel", response_model=SalesDocumentOut)
def post_cancel_sale(
    sales_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SalesDocumentOut:
    tid = _auth(db, auth, "sales:confirm")
    return cancel_sales_document(db, tenant_id=tid, actor_user_id=auth.user.id, sales_id=sales_id)


@sales_router.post(
    "/{sales_id}/returns", response_model=SalesReturnOut, status_code=status.HTTP_201_CREATED
)
def post_sale_return(
    sales_id: uuid.UUID,
    payload: SalesReturnCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SalesReturnOut:
    tid = _auth(db, auth, "sales:return")
    return create_sales_return(
        db, tenant_id=tid, actor_user_id=auth.user.id, sales_id=sales_id, payload=payload
    )


@sales_router.post("/{sales_id}/payments", response_model=SalesDocumentOut)
def post_sale_payment(
    sales_id: uuid.UUID,
    payload: RecordPaymentRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SalesDocumentOut:
    tid = _auth(db, auth, "sales:write")
    return record_customer_payment(
        db, tenant_id=tid, actor_user_id=auth.user.id, sales_id=sales_id, payload=payload
    )


@sales_router.get("/{sales_id}/pdf")
def get_sale_pdf(
    sales_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid = _auth(db, auth, "sales:read")
    pdf, fname = render_document_pdf_bytes(
        db, tenant_id=tid, document_type="sales_document", document_id=sales_id
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{fname}"'},
    )


# Quotations
@quotes_router.get("", response_model=list[QuotationOut])
def get_all_quotations(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[QuotationOut]:
    tid = _auth(db, auth, "quotations:read")
    return list_quotations(db, tid)


@quotes_router.post("", response_model=QuotationOut, status_code=status.HTTP_201_CREATED)
def post_quotation(
    payload: QuotationCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> QuotationOut:
    tid = _auth(db, auth, "quotations:write")
    return create_quotation(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)


@quotes_router.get("/{quotation_id}", response_model=QuotationOut)
def get_single_quotation(
    quotation_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> QuotationOut:
    tid = _auth(db, auth, "quotations:read")
    return get_quotation(db, tid, quotation_id)


@quotes_router.post("/{quotation_id}/convert", response_model=OrderOut)
def post_convert_quotation(
    quotation_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> OrderOut:
    tid = _auth(db, auth, "quotations:write")
    return convert_quotation_to_order(
        db, tenant_id=tid, actor_user_id=auth.user.id, quotation_id=quotation_id
    )


@quotes_router.get("/{quotation_id}/pdf")
def get_quotation_pdf(
    quotation_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid = _auth(db, auth, "quotations:read")
    pdf, fname = render_document_pdf_bytes(
        db, tenant_id=tid, document_type="quotation", document_id=quotation_id
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{fname}"'},
    )


# Orders
@orders_router.get("", response_model=list[OrderOut])
def get_all_orders(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[OrderOut]:
    tid = _auth(db, auth, "orders:read")
    return list_orders(db, tid)


@orders_router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def post_order(
    payload: OrderCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> OrderOut:
    tid = _auth(db, auth, "orders:write")
    return create_order(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)


@orders_router.put("/{order_id}/status", response_model=OrderOut)
def put_order_status(
    order_id: uuid.UUID,
    payload: UpdateStatusRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> OrderOut:
    tid = _auth(db, auth, "orders:write")
    return update_order_status(db, tenant_id=tid, order_id=order_id, next_status=payload.status)
