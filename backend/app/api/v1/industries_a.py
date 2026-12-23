"""Phase 7 industry routes: 7A Retail & Wholesale, 7B Restaurant & Cafe (incl. KDS WS)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.auth.security import decode_access_token
from app.database.session import get_db, get_session_factory
from app.industries.common import authorize_any_module
from app.industries.config import (
    IndustryConfigOut,
    IndustryConfigUpdate,
    get_industry_config,
    upsert_industry_config,
)
from app.industries.restaurant import service as rest_svc
from app.industries.restaurant.ws_manager import kds_manager
from app.industries.retail import service as retail_svc

retail_router = APIRouter(prefix="/retail", tags=["Industry: Retail & Wholesale"])
restaurant_router = APIRouter(prefix="/restaurant", tags=["Industry: Restaurant & Cafe"])

_RETAIL_MODS = ("pos", "barcode_management", "product_variants", "wholesale_pricing")
_REST_MODS = (
    "digital_menu",
    "table_management",
    "restaurant_orders",
    "kitchen_display",
    "recipe_management",
    "restaurant_billing",
)


def _auth_retail(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_any_module(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_keys=_RETAIL_MODS,
        permission=perm,
    )
    return tid


def _auth_rest(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_any_module(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_keys=_REST_MODS,
        permission=perm,
    )
    return tid


# --- 7A Retail & Wholesale ---
@retail_router.get("/dashboard")
def retail_dash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    return retail_svc.get_retail_dashboard(db, _auth_retail(db, auth, "retail:read"))


@retail_router.get("/config", response_model=IndustryConfigOut)
def retail_get_cfg(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> IndustryConfigOut:
    tid = _auth_retail(db, auth, "retail:read")
    return IndustryConfigOut(
        industry_key="retail",
        settings=get_industry_config(db, tenant_id=tid, industry_key="retail"),
    )


@retail_router.put("/config", response_model=IndustryConfigOut)
def retail_put_cfg(
    payload: IndustryConfigUpdate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> IndustryConfigOut:
    tid = _auth_retail(db, auth, "retail:write")
    return IndustryConfigOut(
        industry_key="retail",
        settings=upsert_industry_config(
            db,
            tenant_id=tid,
            industry_key="retail",
            actor_user_id=auth.user.id,
            new_settings=payload.settings,
        ),
    )


@retail_router.get("/outlets", response_model=list[retail_svc.OutletOut])
def get_outlets(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[retail_svc.OutletOut]:
    return [
        retail_svc.OutletOut.model_validate(o)
        for o in retail_svc.list_outlets(db, _auth_retail(db, auth, "retail:read"))
    ]


@retail_router.post(
    "/outlets", response_model=retail_svc.OutletOut, status_code=status.HTTP_201_CREATED
)
def post_outlet(
    payload: retail_svc.OutletCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> retail_svc.OutletOut:
    tid = _auth_retail(db, auth, "retail:write")
    return retail_svc.OutletOut.model_validate(
        retail_svc.create_outlet(db, tenant_id=tid, payload=payload)
    )


@retail_router.get("/terminals", response_model=list[retail_svc.TerminalOut])
def get_terminals(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[retail_svc.TerminalOut]:
    return [
        retail_svc.TerminalOut.model_validate(t)
        for t in retail_svc.list_terminals(db, _auth_retail(db, auth, "retail:read"))
    ]


@retail_router.post(
    "/terminals", response_model=retail_svc.TerminalOut, status_code=status.HTTP_201_CREATED
)
def post_terminal(
    payload: retail_svc.TerminalCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> retail_svc.TerminalOut:
    tid = _auth_retail(db, auth, "retail:write")
    return retail_svc.TerminalOut.model_validate(
        retail_svc.create_terminal(db, tenant_id=tid, payload=payload)
    )


@retail_router.get("/sessions", response_model=list[retail_svc.PosSessionOut])
def get_sessions(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[retail_svc.PosSessionOut]:
    return [
        retail_svc.PosSessionOut.model_validate(s)
        for s in retail_svc.list_pos_sessions(db, _auth_retail(db, auth, "retail:read"))
    ]


@retail_router.post(
    "/sessions/open", response_model=retail_svc.PosSessionOut, status_code=status.HTTP_201_CREATED
)
def post_open_session(
    payload: retail_svc.PosSessionOpen,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> retail_svc.PosSessionOut:
    tid = _auth_retail(db, auth, "retail:pos")
    return retail_svc.PosSessionOut.model_validate(
        retail_svc.open_pos_session(
            db, tenant_id=tid, cashier_user_id=auth.user.id, payload=payload
        )
    )


@retail_router.post("/sessions/{session_id}/close", response_model=retail_svc.PosSessionOut)
def post_close_session(
    session_id: uuid.UUID,
    payload: retail_svc.PosSessionClose,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> retail_svc.PosSessionOut:
    tid = _auth_retail(db, auth, "retail:pos")
    return retail_svc.PosSessionOut.model_validate(
        retail_svc.close_pos_session(db, tenant_id=tid, session_id=session_id, payload=payload)
    )


@retail_router.get("/barcode-lookup")
def get_barcode_lookup(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    q: str = Query(..., min_length=1),
) -> list[dict[str, Any]]:
    return retail_svc.barcode_lookup(db, tenant_id=_auth_retail(db, auth, "retail:read"), query=q)


@retail_router.post(
    "/pos/checkout",
    response_model=retail_svc.PosTransactionOut,
    status_code=status.HTTP_201_CREATED,
)
def post_pos_checkout(
    payload: retail_svc.PosCheckoutRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> retail_svc.PosTransactionOut:
    tid = _auth_retail(db, auth, "retail:pos")
    return retail_svc.PosTransactionOut.model_validate(
        retail_svc.checkout_pos(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@retail_router.get("/price-lists", response_model=list[retail_svc.PriceListOut])
def get_price_lists(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[retail_svc.PriceListOut]:
    return [
        retail_svc.PriceListOut.model_validate(p)
        for p in retail_svc.list_price_lists(db, _auth_retail(db, auth, "retail:read"))
    ]


@retail_router.post(
    "/price-lists", response_model=retail_svc.PriceListOut, status_code=status.HTTP_201_CREATED
)
def post_price_list(
    payload: retail_svc.PriceListCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> retail_svc.PriceListOut:
    tid = _auth_retail(db, auth, "retail:write")
    return retail_svc.PriceListOut.model_validate(
        retail_svc.create_price_list(db, tenant_id=tid, payload=payload)
    )


@retail_router.get("/dealers", response_model=list[retail_svc.DealerOut])
def get_dealers(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[retail_svc.DealerOut]:
    return [
        retail_svc.DealerOut.model_validate(d)
        for d in retail_svc.list_dealers(db, _auth_retail(db, auth, "retail:read"))
    ]


@retail_router.post(
    "/dealers", response_model=retail_svc.DealerOut, status_code=status.HTTP_201_CREATED
)
def post_dealer(
    payload: retail_svc.DealerCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> retail_svc.DealerOut:
    tid = _auth_retail(db, auth, "retail:write")
    return retail_svc.DealerOut.model_validate(
        retail_svc.create_dealer(db, tenant_id=tid, payload=payload)
    )


# --- 7B Restaurant & Cafe ---
@restaurant_router.get("/dashboard")
def rest_dash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    return rest_svc.get_restaurant_dashboard(db, _auth_rest(db, auth, "restaurant:read"))


@restaurant_router.get("/tables", response_model=list[rest_svc.TableOut])
def get_tables(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[rest_svc.TableOut]:
    return [
        rest_svc.TableOut.model_validate(t)
        for t in rest_svc.list_tables(db, _auth_rest(db, auth, "restaurant:read"))
    ]


@restaurant_router.post(
    "/tables", response_model=rest_svc.TableOut, status_code=status.HTTP_201_CREATED
)
def post_table(
    payload: rest_svc.TableCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> rest_svc.TableOut:
    tid = _auth_rest(db, auth, "restaurant:write")
    return rest_svc.TableOut.model_validate(
        rest_svc.create_table(db, tenant_id=tid, payload=payload)
    )


@restaurant_router.get("/menu-items", response_model=list[rest_svc.MenuItemOut])
def get_menu(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[rest_svc.MenuItemOut]:
    return [
        rest_svc.MenuItemOut.model_validate(m)
        for m in rest_svc.list_menu_items(db, _auth_rest(db, auth, "restaurant:read"))
    ]


@restaurant_router.post(
    "/menu-items", response_model=rest_svc.MenuItemOut, status_code=status.HTTP_201_CREATED
)
def post_menu_item(
    payload: rest_svc.MenuItemCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> rest_svc.MenuItemOut:
    tid = _auth_rest(db, auth, "restaurant:write")
    return rest_svc.MenuItemOut.model_validate(
        rest_svc.create_menu_item(db, tenant_id=tid, payload=payload)
    )


@restaurant_router.post("/recipes", status_code=status.HTTP_201_CREATED)
def post_recipe(
    payload: rest_svc.RecipeCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth_rest(db, auth, "restaurant:write")
    r = rest_svc.create_recipe(db, tenant_id=tid, payload=payload)
    return {"id": str(r.id), "name": r.name, "menu_item_id": str(r.menu_item_id)}


@restaurant_router.get("/orders", response_model=list[rest_svc.RestaurantOrderOut])
def get_orders(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    active_only: bool = Query(default=False),
) -> list[rest_svc.RestaurantOrderOut]:
    tid = _auth_rest(db, auth, "restaurant:read")
    return [
        rest_svc.RestaurantOrderOut.model_validate(o)
        for o in rest_svc.list_orders(db, tid, active_only=active_only)
    ]


@restaurant_router.post(
    "/orders", response_model=rest_svc.RestaurantOrderOut, status_code=status.HTTP_201_CREATED
)
async def post_order(
    payload: rest_svc.RestaurantOrderCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> rest_svc.RestaurantOrderOut:
    tid = _auth_rest(db, auth, "restaurant:write")
    order = rest_svc.create_order(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    out = rest_svc.RestaurantOrderOut.model_validate(order)
    await kds_manager.broadcast_to_tenant(
        tid, {"event": "order.created", "order": out.model_dump(mode="json")}
    )
    return out


@restaurant_router.post("/orders/{order_id}/status", response_model=rest_svc.RestaurantOrderOut)
async def post_order_status(
    order_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    status_val: str = Query(..., alias="status"),
) -> rest_svc.RestaurantOrderOut:
    perm = "restaurant:cancel" if status_val == "cancelled" else "restaurant:kitchen"
    tid = _auth_rest(db, auth, perm)
    order = rest_svc.update_order_status(
        db, tenant_id=tid, actor_user_id=auth.user.id, order_id=order_id, new_status=status_val
    )
    out = rest_svc.RestaurantOrderOut.model_validate(order)
    await kds_manager.broadcast_to_tenant(
        tid, {"event": "order.updated", "order": out.model_dump(mode="json")}
    )
    return out


@restaurant_router.post("/orders/{order_id}/bill")
def post_bill_order(
    order_id: uuid.UUID,
    payload: rest_svc.BillOrderRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth_rest(db, auth, "restaurant:write")
    return rest_svc.bill_order(
        db, tenant_id=tid, actor_user_id=auth.user.id, order_id=order_id, payload=payload
    )


@restaurant_router.websocket("/ws/kds")
async def kds_websocket(ws: WebSocket, token: str = Query(...)) -> None:
    """Tenant-isolated authenticated WebSocket stream for Kitchen Display updates."""
    try:
        claims = decode_access_token(token)
        user_id = uuid.UUID(claims.sub)
        tenant_id = uuid.UUID(str(claims.tenant_id)) if claims.tenant_id else None
        if tenant_id is None:
            await ws.close(code=1008)
            return
        with get_session_factory()() as db:
            authorize_any_module(
                db,
                user_id=user_id,
                tenant_id=tenant_id,
                module_keys=("kitchen_display", "restaurant_orders"),
                permission="restaurant:kitchen",
            )
    except Exception:
        await ws.close(code=1008)
        return

    await kds_manager.connect(tenant_id, ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        kds_manager.disconnect(tenant_id, ws)
