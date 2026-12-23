"""Sub-phase 7B: Restaurant tables, menu, orders, KDS, idempotent recipe stock & billing."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import ZERO, calculate_line, round_money
from app.core.sequences import next_document_number
from app.industries.common import post_simple_gl
from app.industries.config import get_industry_config
from app.industries.restaurant.models import (
    KitchenOrderStatusHistory,
    KitchenStation,
    Recipe,
    RecipeIngredient,
    RestaurantFloor,
    RestaurantMenuCategory,
    RestaurantMenuItem,
    RestaurantOrder,
    RestaurantOrderItem,
    RestaurantReservation,
    RestaurantTable,
)
from app.inventory.models import Product
from app.inventory.service import ensure_default_warehouse, record_stock_movement


class FloorCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    sort_order: int = 0


class TableCreate(BaseModel):
    floor_id: uuid.UUID | None = None
    table_number: str = Field(..., min_length=1, max_length=24)
    capacity: int = Field(default=4, ge=1, le=50)


class TableOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    floor_id: uuid.UUID | None
    table_number: str
    capacity: int
    status: str


class MenuCategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    sort_order: int = 0


class MenuItemCreate(BaseModel):
    category_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    station_id: uuid.UUID | None = None
    name: str = Field(..., min_length=1, max_length=160)
    description: str | None = None
    price: Decimal = Field(..., ge=0)
    tax_rate: Decimal = Field(default=Decimal("13"), ge=0, le=100)


class MenuItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    category_id: uuid.UUID | None
    name: str
    description: str | None
    price: Decimal
    tax_rate: Decimal
    is_available: bool


class RecipeIngredientIn(BaseModel):
    ingredient_product_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)
    unit_label: str = Field(default="g", max_length=24)


class RecipeCreate(BaseModel):
    menu_item_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=160)
    yield_qty: Decimal = Field(default=Decimal("1"), gt=0)
    ingredients: list[RecipeIngredientIn] = Field(..., min_length=1)


class OrderLineIn(BaseModel):
    menu_item_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)
    special_instructions: str | None = None


class RestaurantOrderCreate(BaseModel):
    order_type: str = Field(default="dine_in", pattern="^(dine_in|takeaway|delivery)$")
    table_id: uuid.UUID | None = None
    notes: str | None = None
    items: list[OrderLineIn] = Field(..., min_length=1)


class RestaurantOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    order_number: str
    order_type: str
    table_id: uuid.UUID | None
    status: str
    subtotal: Decimal
    service_charge: Decimal
    tax_total: Decimal
    grand_total: Decimal
    ingredients_deducted: bool
    notes: str | None
    created_at: datetime


class BillOrderRequest(BaseModel):
    payment_method: str = Field(default="cash", max_length=40)
    split_count: int = Field(default=1, ge=1, le=20)


class ReservationCreate(BaseModel):
    table_id: uuid.UUID | None = None
    guest_name: str = Field(..., min_length=1, max_length=160)
    phone: str | None = None
    party_size: int = Field(default=2, ge=1, le=50)
    reserved_for: datetime


def create_floor(
    session: Session, *, tenant_id: uuid.UUID, payload: FloorCreate
) -> RestaurantFloor:
    f = RestaurantFloor(
        tenant_id=tenant_id, name=payload.name.strip(), sort_order=payload.sort_order
    )
    session.add(f)
    session.flush()
    session.refresh(f)
    session.commit()
    return f


def create_table(
    session: Session, *, tenant_id: uuid.UUID, payload: TableCreate
) -> RestaurantTable:
    num = payload.table_number.strip().upper()
    dup = session.execute(
        select(RestaurantTable.id).where(
            RestaurantTable.tenant_id == tenant_id, RestaurantTable.table_number == num
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="TABLE_EXISTS", message="Table number already exists.", status_code=409)
    t = RestaurantTable(
        tenant_id=tenant_id,
        floor_id=payload.floor_id,
        table_number=num,
        capacity=payload.capacity,
    )
    session.add(t)
    session.flush()
    session.refresh(t)
    session.commit()
    return t


def list_tables(session: Session, tenant_id: uuid.UUID) -> list[RestaurantTable]:
    return list(
        session.execute(
            select(RestaurantTable)
            .where(RestaurantTable.tenant_id == tenant_id)
            .order_by(RestaurantTable.table_number)
        )
        .scalars()
        .all()
    )


def create_menu_category(
    session: Session, *, tenant_id: uuid.UUID, payload: MenuCategoryCreate
) -> RestaurantMenuCategory:
    c = RestaurantMenuCategory(
        tenant_id=tenant_id, name=payload.name.strip(), sort_order=payload.sort_order
    )
    session.add(c)
    session.flush()
    session.refresh(c)
    session.commit()
    return c


def create_menu_item(
    session: Session, *, tenant_id: uuid.UUID, payload: MenuItemCreate
) -> RestaurantMenuItem:
    item = RestaurantMenuItem(
        tenant_id=tenant_id,
        category_id=payload.category_id,
        product_id=payload.product_id,
        station_id=payload.station_id,
        name=payload.name.strip(),
        description=payload.description,
        price=round_money(payload.price),
        tax_rate=round_money(payload.tax_rate),
    )
    session.add(item)
    session.flush()
    session.refresh(item)
    session.commit()
    return item


def list_menu_items(session: Session, tenant_id: uuid.UUID) -> list[RestaurantMenuItem]:
    return list(
        session.execute(
            select(RestaurantMenuItem)
            .where(RestaurantMenuItem.tenant_id == tenant_id)
            .order_by(RestaurantMenuItem.name)
        )
        .scalars()
        .all()
    )


def create_station(
    session: Session, *, tenant_id: uuid.UUID, code: str, name: str
) -> KitchenStation:
    s = KitchenStation(tenant_id=tenant_id, code=code.strip().upper(), name=name.strip())
    session.add(s)
    session.flush()
    session.refresh(s)
    session.commit()
    return s


def create_recipe(session: Session, *, tenant_id: uuid.UUID, payload: RecipeCreate) -> Recipe:
    mi = session.get(RestaurantMenuItem, payload.menu_item_id)
    if mi is None or mi.tenant_id != tenant_id:
        raise AppError(code="MENU_ITEM_NOT_FOUND", message="Menu item not found.", status_code=404)
    rec = Recipe(
        tenant_id=tenant_id,
        menu_item_id=mi.id,
        name=payload.name.strip(),
        yield_qty=round_money(payload.yield_qty),
    )
    session.add(rec)
    session.flush()
    for ing in payload.ingredients:
        prod = session.get(Product, ing.ingredient_product_id)
        if prod is None or prod.tenant_id != tenant_id:
            raise AppError(
                code="PRODUCT_NOT_FOUND", message="Ingredient product not found.", status_code=404
            )
        session.add(
            RecipeIngredient(
                tenant_id=tenant_id,
                recipe_id=rec.id,
                ingredient_product_id=prod.id,
                quantity=round_money(ing.quantity),
                unit_label=ing.unit_label,
            )
        )
    session.flush()
    session.refresh(rec)
    session.commit()
    return rec


def create_reservation(
    session: Session, *, tenant_id: uuid.UUID, payload: ReservationCreate
) -> RestaurantReservation:
    if payload.table_id is not None:
        tbl = session.get(RestaurantTable, payload.table_id)
        if tbl is None or tbl.tenant_id != tenant_id:
            raise AppError(code="TABLE_NOT_FOUND", message="Table not found.", status_code=404)
        tbl.status = "reserved"
    res = RestaurantReservation(
        tenant_id=tenant_id,
        table_id=payload.table_id,
        guest_name=payload.guest_name.strip(),
        phone=payload.phone,
        party_size=payload.party_size,
        reserved_for=payload.reserved_for,
    )
    session.add(res)
    session.flush()
    session.refresh(res)
    session.commit()
    return res


def create_order(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: RestaurantOrderCreate,
) -> RestaurantOrder:
    if payload.table_id is not None:
        tbl = session.execute(
            select(RestaurantTable)
            .where(RestaurantTable.id == payload.table_id, RestaurantTable.tenant_id == tenant_id)
            .with_for_update()
        ).scalar_one_or_none()
        if tbl is None:
            raise AppError(code="TABLE_NOT_FOUND", message="Table not found.", status_code=404)
        tbl.status = "occupied"

    cfg = get_industry_config(session, tenant_id=tenant_id, industry_key="restaurant")
    sc_rate = Decimal(str(cfg.get("service_charge_percent", "0")))
    onum = next_document_number(session, tenant_id=tenant_id, doc_type="rest_order", prefix="KOT")
    order = RestaurantOrder(
        tenant_id=tenant_id,
        order_number=onum,
        order_type=payload.order_type,
        table_id=payload.table_id,
        status="new",
        notes=payload.notes,
        created_by=actor_user_id,
    )
    session.add(order)
    session.flush()

    subtotal = tax_tot = ZERO
    for line in payload.items:
        mi = session.get(RestaurantMenuItem, line.menu_item_id)
        if mi is None or mi.tenant_id != tenant_id:
            raise AppError(
                code="MENU_ITEM_NOT_FOUND", message="Menu item not found.", status_code=404
            )
        calc = calculate_line(
            quantity=line.quantity,
            unit_price=mi.price,
            tax_rate=mi.tax_rate,
            tax_inclusive=False,
        )
        subtotal += calc.taxable_amount
        tax_tot += calc.tax_amount
        session.add(
            RestaurantOrderItem(
                tenant_id=tenant_id,
                order_id=order.id,
                menu_item_id=mi.id,
                name_snapshot=mi.name,
                quantity=calc.quantity,
                unit_price=calc.unit_price,
                special_instructions=line.special_instructions,
                line_total=calc.line_total,
            )
        )
    sc_amt = round_money(subtotal * (sc_rate / Decimal("100")))
    order.subtotal = round_money(subtotal)
    order.service_charge = sc_amt
    order.tax_total = round_money(tax_tot)
    order.grand_total = round_money(subtotal + sc_amt + tax_tot)
    session.add(
        KitchenOrderStatusHistory(
            tenant_id=tenant_id,
            order_id=order.id,
            previous_status=None,
            new_status="new",
            changed_by=actor_user_id,
        )
    )
    session.flush()
    session.refresh(order)
    session.commit()
    return order


def _deduct_recipe_ingredients_once(
    session: Session, *, order: RestaurantOrder, actor_user_id: uuid.UUID
) -> None:
    """Idempotently consume recipe ingredients once per order."""
    if order.ingredients_deducted:
        return
    wh = ensure_default_warehouse(session, order.tenant_id)
    order_items = (
        session.execute(select(RestaurantOrderItem).where(RestaurantOrderItem.order_id == order.id))
        .scalars()
        .all()
    )
    for oi in order_items:
        rec = (
            session.execute(
                select(Recipe).where(
                    Recipe.tenant_id == order.tenant_id, Recipe.menu_item_id == oi.menu_item_id
                )
            )
            .scalars()
            .first()
        )
        if rec is None:
            continue
        ings = (
            session.execute(select(RecipeIngredient).where(RecipeIngredient.recipe_id == rec.id))
            .scalars()
            .all()
        )
        for ing in ings:
            prod = session.get(Product, ing.ingredient_product_id)
            if prod is None or not prod.track_inventory:
                continue
            consume_qty = round_money((ing.quantity / rec.yield_qty) * oi.quantity)
            if consume_qty > ZERO:
                record_stock_movement(
                    session,
                    tenant_id=order.tenant_id,
                    warehouse_id=wh.id,
                    product=prod,
                    movement_type="sales_dispatch",
                    quantity_delta=-consume_qty,
                    reference_type="restaurant_recipe",
                    reference_id=str(order.id),
                    idempotency_key=f"kot-ing:{order.id}:{oi.id}:{ing.id}",
                    notes=f"Recipe consumption for {order.order_number}",
                    performed_by=actor_user_id,
                )
    order.ingredients_deducted = True


def update_order_status(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    order_id: uuid.UUID,
    new_status: str,
) -> RestaurantOrder:
    allowed = ("new", "accepted", "preparing", "ready", "served", "cancelled")
    if new_status not in allowed:
        raise AppError(code="INVALID_STATUS", message="Unsupported KDS status.", status_code=400)
    order = session.execute(
        select(RestaurantOrder)
        .where(RestaurantOrder.id == order_id, RestaurantOrder.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if order is None:
        raise AppError(code="ORDER_NOT_FOUND", message="Order not found.", status_code=404)
    prev = order.status
    order.status = new_status
    if new_status in ("preparing", "ready", "served"):
        _deduct_recipe_ingredients_once(session, order=order, actor_user_id=actor_user_id)
    if new_status == "cancelled" and order.table_id is not None:
        tbl = session.get(RestaurantTable, order.table_id)
        if tbl is not None:
            tbl.status = "available"
    session.add(
        KitchenOrderStatusHistory(
            tenant_id=tenant_id,
            order_id=order.id,
            previous_status=prev,
            new_status=new_status,
            changed_by=actor_user_id,
        )
    )
    session.flush()
    session.refresh(order)
    session.commit()
    return order


def bill_order(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    order_id: uuid.UUID,
    payload: BillOrderRequest,
) -> dict[str, Any]:
    order = session.execute(
        select(RestaurantOrder)
        .where(RestaurantOrder.id == order_id, RestaurantOrder.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if order is None:
        raise AppError(code="ORDER_NOT_FOUND", message="Order not found.", status_code=404)
    if order.status == "cancelled":
        raise AppError(
            code="ORDER_CANCELLED", message="Cannot bill a cancelled order.", status_code=409
        )

    _deduct_recipe_ingredients_once(session, order=order, actor_user_id=actor_user_id)
    cash_code = (
        "1010" if payload.payment_method in ("card", "bank_transfer", "digital_wallet") else "1000"
    )
    post_simple_gl(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        entry_date=date.today(),
        reference_number=order.order_number,
        description=f"Restaurant order billed: {order.order_number}",
        source_module="restaurant",
        source_id=str(order.id),
        idempotency_key=f"rest-bill:{order.id}",
        debit_code=cash_code,
        credit_code="4000",
        amount=order.grand_total,
    )
    order.status = "billed"
    if order.table_id is not None:
        tbl = session.get(RestaurantTable, order.table_id)
        if tbl is not None:
            tbl.status = "available"
    session.commit()
    per_guest = round_money(order.grand_total / Decimal(payload.split_count))
    return {
        "order_id": str(order.id),
        "order_number": order.order_number,
        "grand_total": str(order.grand_total),
        "split_count": payload.split_count,
        "amount_per_split": str(per_guest),
        "status": order.status,
    }


def list_orders(
    session: Session, tenant_id: uuid.UUID, *, active_only: bool = False
) -> list[RestaurantOrder]:
    stmt = select(RestaurantOrder).where(RestaurantOrder.tenant_id == tenant_id)
    if active_only:
        stmt = stmt.where(RestaurantOrder.status.in_(("new", "accepted", "preparing", "ready")))
    return list(session.execute(stmt.order_by(RestaurantOrder.created_at.desc())).scalars().all())


def get_restaurant_dashboard(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    tables = list_tables(session, tenant_id)
    orders = list_orders(session, tenant_id)
    return {
        "total_tables": len(tables),
        "occupied_tables": sum(1 for t in tables if t.status == "occupied"),
        "available_tables": sum(1 for t in tables if t.status == "available"),
        "active_orders": sum(
            1 for o in orders if o.status in ("new", "accepted", "preparing", "ready")
        ),
        "kitchen_pending": sum(1 for o in orders if o.status in ("new", "accepted", "preparing")),
        "today_sales": str(
            round_money(
                sum(
                    (o.grand_total for o in orders if o.status in ("billed", "served")),
                    ZERO,
                )
            )
        ),
    }
