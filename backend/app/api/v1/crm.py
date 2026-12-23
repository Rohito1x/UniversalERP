"""Customer and supplier CRM routes under /api/v1/customers and /api/v1/suppliers."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.crm.schemas import (
    CustomerCreate,
    CustomerOut,
    CustomerUpdate,
    SupplierCreate,
    SupplierOut,
    SupplierUpdate,
)
from app.crm.service import (
    create_customer,
    create_supplier,
    export_customers_csv,
    get_customer,
    get_supplier,
    list_customers,
    list_suppliers,
    update_customer,
    update_supplier,
)
from app.database.session import get_db
from app.inventory.schemas import PaginatedResponse

cust_router = APIRouter(prefix="/customers", tags=["Customers"])
supp_router = APIRouter(prefix="/suppliers", tags=["Suppliers"])


def _auth(db: Session, auth: AuthenticatedContext, mod: str, perm: str) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key=mod,
        permission=perm,
    )
    return tid


@cust_router.get("/export/csv")
def export_csv(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid = _auth(db, auth, "customers", "customers:read")
    return Response(
        content=export_customers_csv(db, tid),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="customers.csv"'},
    )


@cust_router.get("", response_model=PaginatedResponse)
def get_all_customers(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = Query(default=None, max_length=120),
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> PaginatedResponse:
    tid = _auth(db, auth, "customers", "customers:read")
    items, total = list_customers(
        db,
        tenant_id=tid,
        search=search,
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@cust_router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def post_customer(
    payload: CustomerCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerOut:
    tid = _auth(db, auth, "customers", "customers:write")
    return create_customer(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)


@cust_router.get("/{customer_id}", response_model=CustomerOut)
def get_single_customer(
    customer_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerOut:
    tid = _auth(db, auth, "customers", "customers:read")
    return get_customer(db, tid, customer_id)


@cust_router.put("/{customer_id}", response_model=CustomerOut)
def put_customer(
    customer_id: uuid.UUID,
    payload: CustomerUpdate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerOut:
    tid = _auth(db, auth, "customers", "customers:write")
    return update_customer(db, tenant_id=tid, customer_id=customer_id, payload=payload)


# Suppliers
@supp_router.get("", response_model=PaginatedResponse)
def get_all_suppliers(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> PaginatedResponse:
    tid = _auth(db, auth, "suppliers", "suppliers:read")
    items, total = list_suppliers(db, tenant_id=tid, search=search, page=page, page_size=page_size)
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@supp_router.post("", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
def post_supplier(
    payload: SupplierCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SupplierOut:
    tid = _auth(db, auth, "suppliers", "suppliers:write")
    return create_supplier(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)


@supp_router.get("/{supplier_id}", response_model=SupplierOut)
def get_single_supplier(
    supplier_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SupplierOut:
    tid = _auth(db, auth, "suppliers", "suppliers:read")
    return get_supplier(db, tid, supplier_id)


@supp_router.put("/{supplier_id}", response_model=SupplierOut)
def put_supplier(
    supplier_id: uuid.UUID,
    payload: SupplierUpdate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SupplierOut:
    tid = _auth(db, auth, "suppliers", "suppliers:write")
    return update_supplier(db, tenant_id=tid, supplier_id=supplier_id, payload=payload)
