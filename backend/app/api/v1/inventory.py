"""Inventory ledger, adjustments, transfers, low-stock & warehouse routes."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.database.session import get_db
from app.inventory.schemas import (
    InventoryBalanceOut,
    InventoryMovementOut,
    PaginatedResponse,
    StockAdjustmentRequest,
    StockTransferCreate,
    StockTransferOut,
    WarehouseCreate,
    WarehouseLocationCreate,
    WarehouseLocationOut,
    WarehouseOut,
    WarehouseUpdate,
)
from app.inventory.service import (
    add_warehouse_location,
    create_stock_adjustment,
    create_stock_transfer,
    create_warehouse,
    get_low_stock_summary,
    get_warehouse,
    list_inventory_balances,
    list_inventory_movements,
    list_stock_transfers,
    list_warehouses,
    transition_stock_transfer,
    update_warehouse,
)

inv_router = APIRouter(prefix="/inventory", tags=["Inventory & Ledger"])
wh_router = APIRouter(prefix="/warehouses", tags=["Warehouses"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="inventory",
        permission=perm,
    )
    return tid


@inv_router.get("", response_model=list[InventoryBalanceOut])
def get_inventory(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    warehouse_id: uuid.UUID | None = Query(default=None),
    product_id: uuid.UUID | None = Query(default=None),
    low_stock_only: bool = Query(default=False),
) -> list[InventoryBalanceOut]:
    tid = _auth(db, auth, "inventory:read")
    return list_inventory_balances(
        db,
        tenant_id=tid,
        warehouse_id=warehouse_id,
        product_id=product_id,
        low_stock_only=low_stock_only,
    )


@inv_router.get("/movements", response_model=PaginatedResponse)
def get_movements(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    product_id: uuid.UUID | None = Query(default=None),
    warehouse_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
) -> PaginatedResponse:
    tid = _auth(db, auth, "inventory:read")
    rows, total = list_inventory_movements(
        db,
        tenant_id=tid,
        product_id=product_id,
        warehouse_id=warehouse_id,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse(
        items=[InventoryMovementOut.model_validate(m) for m in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@inv_router.post(
    "/adjustments", response_model=InventoryMovementOut, status_code=status.HTTP_201_CREATED
)
def post_adjustment(
    payload: StockAdjustmentRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> InventoryMovementOut:
    tid = _auth(db, auth, "inventory:write")
    mov = create_stock_adjustment(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return InventoryMovementOut.model_validate(mov)


@inv_router.get("/transfers", response_model=list[StockTransferOut])
def get_transfers(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[StockTransferOut]:
    tid = _auth(db, auth, "inventory:read")
    return list_stock_transfers(db, tid)


@inv_router.post("/transfers", response_model=StockTransferOut, status_code=status.HTTP_201_CREATED)
def post_transfer(
    payload: StockTransferCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> StockTransferOut:
    tid = _auth(db, auth, "inventory:write")
    return create_stock_transfer(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)


@inv_router.post("/transfers/{transfer_id}/{action}", response_model=StockTransferOut)
def post_transfer_action(
    transfer_id: uuid.UUID,
    action: str,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> StockTransferOut:
    tid = _auth(db, auth, "inventory:write")
    return transition_stock_transfer(
        db, tenant_id=tid, actor_user_id=auth.user.id, transfer_id=transfer_id, action=action
    )


@inv_router.get("/low-stock")
def get_low_stock(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, "inventory:read")
    return get_low_stock_summary(db, tid)


# Warehouses
@wh_router.get("", response_model=list[WarehouseOut])
def get_warehouses(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[WarehouseOut]:
    tid = _auth(db, auth, "warehouses:read")
    return [WarehouseOut.model_validate(w) for w in list_warehouses(db, tid)]


@wh_router.post("", response_model=WarehouseOut, status_code=status.HTTP_201_CREATED)
def post_warehouse(
    payload: WarehouseCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WarehouseOut:
    tid = _auth(db, auth, "warehouses:write")
    return WarehouseOut.model_validate(
        create_warehouse(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@wh_router.get("/{warehouse_id}", response_model=WarehouseOut)
def get_single_warehouse(
    warehouse_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WarehouseOut:
    tid = _auth(db, auth, "warehouses:read")
    return WarehouseOut.model_validate(get_warehouse(db, tid, warehouse_id))


@wh_router.put("/{warehouse_id}", response_model=WarehouseOut)
def put_warehouse(
    warehouse_id: uuid.UUID,
    payload: WarehouseUpdate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WarehouseOut:
    tid = _auth(db, auth, "warehouses:write")
    return WarehouseOut.model_validate(
        update_warehouse(db, tenant_id=tid, warehouse_id=warehouse_id, payload=payload)
    )


@wh_router.post(
    "/{warehouse_id}/locations",
    response_model=WarehouseLocationOut,
    status_code=status.HTTP_201_CREATED,
)
def post_location(
    warehouse_id: uuid.UUID,
    payload: WarehouseLocationCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> WarehouseLocationOut:
    tid = _auth(db, auth, "warehouses:write")
    return WarehouseLocationOut.model_validate(
        add_warehouse_location(db, tenant_id=tid, warehouse_id=warehouse_id, payload=payload)
    )
