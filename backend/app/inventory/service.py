"""Core catalog, warehouse, immutable stock ledger, FIFO/WAC costing & transfer services."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import status
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_tenant_event
from app.business.file_security import validate_and_sanitize_logo
from app.business.storage import ObjectStorageBackend, get_object_storage
from app.core.exceptions import AppError
from app.core.money import ZERO, compute_weighted_average_cost, round_money, to_decimal
from app.core.sequences import next_document_number
from app.inventory.models import (
    InventoryBalance,
    InventoryCostLayer,
    InventoryMovement,
    Product,
    ProductBrand,
    ProductCategory,
    ProductImage,
    ProductVariant,
    StockTransfer,
    StockTransferItem,
    UnitOfMeasure,
    Warehouse,
    WarehouseLocation,
)
from app.inventory.schemas import (
    BrandCreate,
    BulkImportResult,
    CategoryCreate,
    InventoryBalanceOut,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    ProductVariantCreate,
    ProductVariantOut,
    StockAdjustmentRequest,
    StockTransferCreate,
    StockTransferItemOut,
    StockTransferOut,
    UnitCreate,
    WarehouseCreate,
    WarehouseLocationCreate,
    WarehouseUpdate,
)


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _lock_or_create_balance(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    variant_id: uuid.UUID | None,
) -> InventoryBalance:
    """Concurrency-safe balance row acquisition using INSERT..ON CONFLICT + SELECT FOR UPDATE."""
    session.execute(
        text(
            """
            INSERT INTO inventory_balances
                (id, tenant_id, warehouse_id, product_id, variant_id,
                 on_hand_qty, reserved_qty, avg_unit_cost)
            VALUES
                (:id, :tenant_id, :warehouse_id, :product_id, :variant_id, 0, 0, 0)
            ON CONFLICT (tenant_id, warehouse_id, product_id, variant_id) DO NOTHING
            """
        ),
        {
            "id": uuid.uuid4(),
            "tenant_id": tenant_id,
            "warehouse_id": warehouse_id,
            "product_id": product_id,
            "variant_id": variant_id,
        },
    )
    stmt = select(InventoryBalance).where(
        InventoryBalance.tenant_id == tenant_id,
        InventoryBalance.warehouse_id == warehouse_id,
        InventoryBalance.product_id == product_id,
    )
    if variant_id is None:
        stmt = stmt.where(InventoryBalance.variant_id.is_(None))
    else:
        stmt = stmt.where(InventoryBalance.variant_id == variant_id)
    bal = session.execute(stmt.with_for_update()).scalar_one()
    return bal


def record_stock_movement(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    product: Product,
    variant_id: uuid.UUID | None = None,
    movement_type: str,
    quantity_delta: Decimal,
    unit_cost: Decimal | None = None,
    reference_type: str | None = None,
    reference_id: str | None = None,
    idempotency_key: str | None = None,
    notes: str | None = None,
    performed_by: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
) -> InventoryMovement:
    """Single atomic gateway for all stock updates & immutable ledger writes.

    Supports both Weighted-Average and FIFO costing layers separately from quantities.
    Prevents concurrent overselling via row-level ``SELECT ... FOR UPDATE`` locking.
    """
    if idempotency_key:
        existing_mov = session.execute(
            select(InventoryMovement).where(
                InventoryMovement.tenant_id == tenant_id,
                InventoryMovement.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()
        if existing_mov is not None:
            return existing_mov

    delta = round_money(quantity_delta)
    if delta == ZERO:
        raise AppError(
            code="ZERO_MOVEMENT",
            message="Stock movement quantity delta cannot be zero.",
            status_code=400,
        )

    bal = _lock_or_create_balance(
        session,
        tenant_id=tenant_id,
        warehouse_id=warehouse_id,
        product_id=product.id,
        variant_id=variant_id,
    )
    new_qty = round_money(bal.on_hand_qty + delta)

    if new_qty < ZERO and not product.allow_negative_stock:
        raise AppError(
            code="INSUFFICIENT_STOCK",
            message=(
                f"Insufficient stock for SKU '{product.sku}'. "
                f"Available: {bal.on_hand_qty}, requested reduction: {abs(delta)}."
            ),
            status_code=status.HTTP_409_CONFLICT,
        )

    # Determine unit cost & update costing layers cleanly separated from quantity logic.
    if delta > ZERO:
        effective_cost = round_money(
            unit_cost if unit_cost is not None else (bal.avg_unit_cost or product.purchase_price)
        )
        new_avg = compute_weighted_average_cost(
            existing_qty=bal.on_hand_qty,
            existing_avg_cost=bal.avg_unit_cost,
            incoming_qty=delta,
            incoming_unit_cost=effective_cost,
        )
        bal.avg_unit_cost = new_avg
        movement_unit_cost = effective_cost
    else:
        needed = abs(delta)
        if product.costing_method == "fifo":
            layers_stmt = (
                select(InventoryCostLayer)
                .where(
                    InventoryCostLayer.tenant_id == tenant_id,
                    InventoryCostLayer.warehouse_id == warehouse_id,
                    InventoryCostLayer.product_id == product.id,
                    InventoryCostLayer.remaining_qty > ZERO,
                )
                .order_by(InventoryCostLayer.received_at.asc(), InventoryCostLayer.id.asc())
                .with_for_update()
            )
            if variant_id is None:
                layers_stmt = layers_stmt.where(InventoryCostLayer.variant_id.is_(None))
            else:
                layers_stmt = layers_stmt.where(InventoryCostLayer.variant_id == variant_id)
            layers = list(session.execute(layers_stmt).scalars().all())
            rem = needed
            cost_sum = ZERO
            for layer in layers:
                if rem <= ZERO:
                    break
                take = min(layer.remaining_qty, rem)
                layer.remaining_qty = round_money(layer.remaining_qty - take)
                cost_sum += take * layer.unit_cost
                rem = round_money(rem - take)
            if rem > ZERO:
                fallback_cost = bal.avg_unit_cost or product.purchase_price
                cost_sum += rem * fallback_cost
            movement_unit_cost = round_money(cost_sum / needed)
        else:
            movement_unit_cost = round_money(
                unit_cost
                if unit_cost is not None
                else (bal.avg_unit_cost or product.purchase_price)
            )

    bal.on_hand_qty = new_qty
    mov = InventoryMovement(
        tenant_id=tenant_id,
        warehouse_id=warehouse_id,
        location_id=location_id,
        product_id=product.id,
        variant_id=variant_id,
        movement_type=movement_type,
        quantity_delta=delta,
        unit_cost=movement_unit_cost,
        total_cost=round_money(abs(delta) * movement_unit_cost),
        balance_after=new_qty,
        reference_type=reference_type,
        reference_id=reference_id,
        idempotency_key=idempotency_key,
        notes=notes,
        performed_by=performed_by,
    )
    session.add(mov)
    session.flush()

    if delta > ZERO and product.costing_method == "fifo":
        session.add(
            InventoryCostLayer(
                tenant_id=tenant_id,
                warehouse_id=warehouse_id,
                product_id=product.id,
                variant_id=variant_id,
                source_movement_id=mov.id,
                original_qty=delta,
                remaining_qty=delta,
                unit_cost=movement_unit_cost,
            )
        )
        session.flush()
    return mov


# ---------------------------------------------------------------------------
# Catalog Helpers: Units, Categories, Brands, Products & Variants
# ---------------------------------------------------------------------------


def create_unit(session: Session, *, tenant_id: uuid.UUID, payload: UnitCreate) -> UnitOfMeasure:
    u = UnitOfMeasure(
        tenant_id=tenant_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        allow_decimal=payload.allow_decimal,
    )
    session.add(u)
    try:
        session.flush()
    except IntegrityError as exc:
        raise AppError(
            code="UNIT_EXISTS", message="Unit code already exists.", status_code=409
        ) from exc
    session.refresh(u)
    session.commit()
    return u


def list_units(session: Session, tenant_id: uuid.UUID) -> list[UnitOfMeasure]:
    return list(
        session.execute(
            select(UnitOfMeasure)
            .where(UnitOfMeasure.tenant_id == tenant_id)
            .order_by(UnitOfMeasure.name.asc())
        )
        .scalars()
        .all()
    )


def create_category(
    session: Session, *, tenant_id: uuid.UUID, payload: CategoryCreate
) -> ProductCategory:
    c = ProductCategory(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        parent_id=payload.parent_id,
        description=payload.description,
    )
    session.add(c)
    try:
        session.flush()
    except IntegrityError as exc:
        raise AppError(
            code="CATEGORY_EXISTS", message="Category name already exists.", status_code=409
        ) from exc
    session.refresh(c)
    session.commit()
    return c


def list_categories(session: Session, tenant_id: uuid.UUID) -> list[ProductCategory]:
    return list(
        session.execute(
            select(ProductCategory)
            .where(ProductCategory.tenant_id == tenant_id)
            .order_by(ProductCategory.name.asc())
        )
        .scalars()
        .all()
    )


def create_brand(session: Session, *, tenant_id: uuid.UUID, payload: BrandCreate) -> ProductBrand:
    b = ProductBrand(tenant_id=tenant_id, name=payload.name.strip())
    session.add(b)
    try:
        session.flush()
    except IntegrityError as exc:
        raise AppError(
            code="BRAND_EXISTS", message="Brand name already exists.", status_code=409
        ) from exc
    session.refresh(b)
    session.commit()
    return b


def list_brands(session: Session, tenant_id: uuid.UUID) -> list[ProductBrand]:
    return list(
        session.execute(
            select(ProductBrand)
            .where(ProductBrand.tenant_id == tenant_id)
            .order_by(ProductBrand.name.asc())
        )
        .scalars()
        .all()
    )


def _assemble_product_out(session: Session, prod: Product) -> ProductOut:
    variants = list(
        session.execute(
            select(ProductVariant)
            .where(ProductVariant.product_id == prod.id)
            .order_by(ProductVariant.sku.asc())
        )
        .scalars()
        .all()
    )
    total_qty = session.execute(
        select(func.coalesce(func.sum(InventoryBalance.on_hand_qty), 0)).where(
            InventoryBalance.tenant_id == prod.tenant_id,
            InventoryBalance.product_id == prod.id,
        )
    ).scalar_one()
    return ProductOut(
        id=prod.id,
        sku=prod.sku,
        barcode=prod.barcode,
        name=prod.name,
        description=prod.description,
        product_type=prod.product_type,
        category_id=prod.category_id,
        brand_id=prod.brand_id,
        unit_id=prod.unit_id,
        purchase_price=prod.purchase_price,
        selling_price=prod.selling_price,
        wholesale_price=prod.wholesale_price,
        min_selling_price=prod.min_selling_price,
        tax_category=prod.tax_category,
        tax_rate=prod.tax_rate,
        tax_inclusive=prod.tax_inclusive,
        costing_method=prod.costing_method,
        track_inventory=prod.track_inventory,
        allow_negative_stock=prod.allow_negative_stock,
        min_stock_level=prod.min_stock_level,
        max_stock_level=prod.max_stock_level,
        attributes_schema=dict(prod.attributes_schema or {}),
        status=prod.status,
        created_at=prod.created_at,
        updated_at=prod.updated_at,
        variants=[ProductVariantOut.model_validate(v) for v in variants],
        total_on_hand=Decimal(str(total_qty)),
    )


def ensure_default_warehouse(session: Session, tenant_id: uuid.UUID) -> Warehouse:
    wh = (
        session.execute(
            select(Warehouse)
            .where(Warehouse.tenant_id == tenant_id, Warehouse.is_active.is_(True))
            .order_by(Warehouse.is_default.desc(), Warehouse.created_at.asc())
        )
        .scalars()
        .first()
    )
    if wh is None:
        wh = Warehouse(
            tenant_id=tenant_id,
            code="MAIN",
            name="Main Warehouse",
            is_default=True,
            is_active=True,
        )
        session.add(wh)
        session.flush()
    return wh


def create_product(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: ProductCreate,
) -> ProductOut:
    clean_sku = payload.sku.strip().upper()
    dup = session.execute(
        select(Product.id).where(Product.tenant_id == tenant_id, Product.sku == clean_sku)
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="DUPLICATE_SKU",
            message=f"Product SKU '{clean_sku}' already exists in this workspace.",
            status_code=status.HTTP_409_CONFLICT,
        )

    track = False if payload.product_type in ("service", "digital") else payload.track_inventory
    prod = Product(
        tenant_id=tenant_id,
        sku=clean_sku,
        barcode=payload.barcode.strip() if payload.barcode else None,
        name=payload.name.strip(),
        description=payload.description,
        product_type=payload.product_type,
        category_id=payload.category_id,
        brand_id=payload.brand_id,
        unit_id=payload.unit_id,
        purchase_price=round_money(payload.purchase_price),
        selling_price=round_money(payload.selling_price),
        wholesale_price=round_money(payload.wholesale_price)
        if payload.wholesale_price is not None
        else None,
        min_selling_price=round_money(payload.min_selling_price)
        if payload.min_selling_price is not None
        else None,
        tax_category=payload.tax_category.strip().lower(),
        tax_rate=round_money(payload.tax_rate),
        tax_inclusive=payload.tax_inclusive,
        costing_method=payload.costing_method,
        track_inventory=track,
        allow_negative_stock=payload.allow_negative_stock,
        min_stock_level=round_money(payload.min_stock_level),
        max_stock_level=round_money(payload.max_stock_level)
        if payload.max_stock_level is not None
        else None,
        attributes_schema=payload.attributes_schema,
        status="active",
    )
    session.add(prod)
    session.flush()

    for var in payload.variants:
        var_sku = var.sku.strip().upper()
        var_dup = session.execute(
            select(ProductVariant.id).where(
                ProductVariant.tenant_id == tenant_id, ProductVariant.sku == var_sku
            )
        ).scalar_one_or_none()
        if var_dup is not None or var_sku == clean_sku:
            raise AppError(
                code="DUPLICATE_SKU",
                message=f"Variant SKU '{var_sku}' duplicates an existing SKU.",
                status_code=409,
            )
        session.add(
            ProductVariant(
                tenant_id=tenant_id,
                product_id=prod.id,
                sku=var_sku,
                barcode=var.barcode.strip() if var.barcode else None,
                variant_name=var.variant_name.strip(),
                attributes=var.attributes,
                purchase_price=round_money(var.purchase_price)
                if var.purchase_price is not None
                else None,
                selling_price=round_money(var.selling_price)
                if var.selling_price is not None
                else None,
                wholesale_price=round_money(var.wholesale_price)
                if var.wholesale_price is not None
                else None,
                min_selling_price=round_money(var.min_selling_price)
                if var.min_selling_price is not None
                else None,
            )
        )
    session.flush()

    if track and payload.opening_stock > ZERO:
        wh = (
            session.get(Warehouse, payload.opening_warehouse_id)
            if payload.opening_warehouse_id
            else ensure_default_warehouse(session, tenant_id)
        )
        if wh is None or wh.tenant_id != tenant_id:
            raise AppError(
                code="WAREHOUSE_NOT_FOUND", message="Warehouse not found.", status_code=404
            )
        record_stock_movement(
            session,
            tenant_id=tenant_id,
            warehouse_id=wh.id,
            product=prod,
            movement_type="opening_balance",
            quantity_delta=payload.opening_stock,
            unit_cost=prod.purchase_price,
            reference_type="product",
            reference_id=str(prod.id),
            notes="Opening stock balance on product creation",
            performed_by=actor_user_id,
        )

    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="product.created",
        resource_type="product",
        resource_id=str(prod.id),
        metadata={"sku": prod.sku, "product_type": prod.product_type},
    )
    out = _assemble_product_out(session, prod)
    session.commit()
    return out


def add_product_variant(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    payload: ProductVariantCreate,
) -> ProductVariantOut:
    prod = session.get(Product, product_id)
    if prod is None or prod.tenant_id != tenant_id:
        raise AppError(code="PRODUCT_NOT_FOUND", message="Product not found.", status_code=404)
    var_sku = payload.sku.strip().upper()
    dup = session.execute(
        select(ProductVariant.id).where(
            ProductVariant.tenant_id == tenant_id, ProductVariant.sku == var_sku
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="DUPLICATE_SKU",
            message=f"Variant SKU '{var_sku}' already exists.",
            status_code=409,
        )
    var = ProductVariant(
        tenant_id=tenant_id,
        product_id=prod.id,
        sku=var_sku,
        barcode=payload.barcode.strip() if payload.barcode else None,
        variant_name=payload.variant_name.strip(),
        attributes=payload.attributes,
        purchase_price=round_money(payload.purchase_price)
        if payload.purchase_price is not None
        else None,
        selling_price=round_money(payload.selling_price)
        if payload.selling_price is not None
        else None,
        wholesale_price=round_money(payload.wholesale_price)
        if payload.wholesale_price is not None
        else None,
        min_selling_price=round_money(payload.min_selling_price)
        if payload.min_selling_price is not None
        else None,
    )
    session.add(var)
    session.flush()
    session.refresh(var)
    out = ProductVariantOut.model_validate(var)
    session.commit()
    return out


def list_products(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    search: str | None = None,
    product_type: str | None = None,
    category_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[ProductOut], int]:
    stmt = select(Product).where(Product.tenant_id == tenant_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(term),
                Product.sku.ilike(term),
                Product.barcode.ilike(term),
            )
        )
    if product_type:
        stmt = stmt.where(Product.product_type == product_type)
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    if status_filter:
        stmt = stmt.where(Product.status == status_filter)
    else:
        stmt = stmt.where(Product.status != "archived")

    total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(Product.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        .scalars()
        .all()
    )
    return [_assemble_product_out(session, p) for p in rows], total


def get_product(session: Session, *, tenant_id: uuid.UUID, product_id: uuid.UUID) -> ProductOut:
    prod = session.get(Product, product_id)
    if prod is None or prod.tenant_id != tenant_id:
        raise AppError(code="PRODUCT_NOT_FOUND", message="Product not found.", status_code=404)
    return _assemble_product_out(session, prod)


def update_product(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    product_id: uuid.UUID,
    payload: ProductUpdate,
) -> ProductOut:
    prod = session.get(Product, product_id)
    if prod is None or prod.tenant_id != tenant_id:
        raise AppError(code="PRODUCT_NOT_FOUND", message="Product not found.", status_code=404)

    for field in (
        "barcode",
        "name",
        "description",
        "category_id",
        "brand_id",
        "unit_id",
        "tax_category",
        "tax_inclusive",
        "costing_method",
        "allow_negative_stock",
        "status",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(prod, field, val)
    for num_field in (
        "purchase_price",
        "selling_price",
        "wholesale_price",
        "min_selling_price",
        "tax_rate",
        "min_stock_level",
        "max_stock_level",
    ):
        val = getattr(payload, num_field)
        if val is not None:
            setattr(prod, num_field, round_money(val))

    session.flush()
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="product.updated",
        resource_type="product",
        resource_id=str(prod.id),
    )
    out = _assemble_product_out(session, prod)
    session.commit()
    return out


def archive_product(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, product_id: uuid.UUID
) -> None:
    prod = session.get(Product, product_id)
    if prod is None or prod.tenant_id != tenant_id:
        raise AppError(code="PRODUCT_NOT_FOUND", message="Product not found.", status_code=404)
    prod.status = "archived"
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="product.archived",
        resource_type="product",
        resource_id=str(prod.id),
    )
    session.commit()


def upload_product_image(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    raw_bytes: bytes,
    raw_filename: str | None,
    storage: ObjectStorageBackend | None = None,
) -> ProductImage:
    prod = session.get(Product, product_id)
    if prod is None or prod.tenant_id != tenant_id:
        raise AppError(code="PRODUCT_NOT_FOUND", message="Product not found.", status_code=404)
    sanitized = validate_and_sanitize_logo(raw_bytes=raw_bytes, raw_filename=raw_filename)
    key = f"tenants/{tenant_id}/products/{product_id}/{uuid.uuid4()}.{sanitized.extension}"
    (storage or get_object_storage()).put_object(
        key=key, data=sanitized.data, content_type=sanitized.mime_type
    )
    img = ProductImage(
        tenant_id=tenant_id,
        product_id=product_id,
        storage_key=key,
        mime_type=sanitized.mime_type,
        file_size=sanitized.file_size,
        sha256_hex=sanitized.sha256_hex,
        is_primary=True,
    )
    session.add(img)
    session.flush()
    session.refresh(img)
    session.commit()
    return img


def export_products_csv(session: Session, tenant_id: uuid.UUID) -> bytes:
    products, _ = list_products(session, tenant_id=tenant_id, page=1, page_size=5000)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "sku",
            "barcode",
            "name",
            "product_type",
            "purchase_price",
            "selling_price",
            "tax_rate",
            "min_stock_level",
            "total_on_hand",
            "status",
        ]
    )
    for p in products:
        writer.writerow(
            [
                p.sku,
                p.barcode or "",
                p.name,
                p.product_type,
                str(p.purchase_price),
                str(p.selling_price),
                str(p.tax_rate),
                str(p.min_stock_level),
                str(p.total_on_hand),
                p.status,
            ]
        )
    return buf.getvalue().encode("utf-8")


def export_products_xlsx(session: Session, tenant_id: uuid.UUID) -> bytes:
    products, _ = list_products(session, tenant_id=tenant_id, page=1, page_size=5000)
    wb = Workbook()
    ws = wb.active
    ws.title = "Products"
    ws.append(
        [
            "sku",
            "barcode",
            "name",
            "product_type",
            "purchase_price",
            "selling_price",
            "tax_rate",
            "min_stock_level",
            "total_on_hand",
            "status",
        ]
    )
    for p in products:
        ws.append(
            [
                p.sku,
                p.barcode or "",
                p.name,
                p.product_type,
                str(p.purchase_price),
                str(p.selling_price),
                str(p.tax_rate),
                str(p.min_stock_level),
                str(p.total_on_hand),
                p.status,
            ]
        )
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def import_products_file(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    filename: str,
    raw_bytes: bytes,
) -> BulkImportResult:
    """Validate every row from CSV or Excel (.xlsx) before committing atomically."""
    rows: list[dict[str, str]] = []
    if filename.lower().endswith(".xlsx"):
        wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        ws = wb.active
        it = ws.iter_rows(values_only=True)
        header = [str(c or "").strip().lower() for c in next(it, ())]
        for raw_row in it:
            if not any(raw_row):
                continue
            rows.append({header[i]: str(raw_row[i] or "").strip() for i in range(len(header))})
    else:
        reader = csv.DictReader(io.StringIO(raw_bytes.decode("utf-8-sig")))
        for r in reader:
            rows.append({(k or "").strip().lower(): (v or "").strip() for k, v in r.items()})

    errors: list[str] = []
    parsed_payloads: list[ProductCreate] = []
    seen_skus: set[str] = set()
    existing_skus = set(
        session.execute(select(Product.sku).where(Product.tenant_id == tenant_id)).scalars().all()
    )

    for idx, r in enumerate(rows, start=2):
        sku = r.get("sku", "").upper()
        name = r.get("name", "")
        if not sku or not name:
            errors.append(f"Row {idx}: sku and name are required.")
            continue
        if sku in seen_skus or sku in existing_skus:
            errors.append(f"Row {idx}: duplicate SKU '{sku}'.")
            continue
        try:
            ptype = r.get("product_type", "physical").lower() or "physical"
            if ptype not in ("physical", "service", "digital"):
                raise ValueError("Invalid product_type")
            p = ProductCreate(
                sku=sku,
                barcode=r.get("barcode") or None,
                name=name,
                product_type=ptype,  # type: ignore[arg-type]
                purchase_price=to_decimal(r.get("purchase_price") or "0"),
                selling_price=to_decimal(r.get("selling_price") or "0"),
                tax_rate=to_decimal(r.get("tax_rate") or "0"),
                min_stock_level=to_decimal(r.get("min_stock_level") or "0"),
                opening_stock=to_decimal(r.get("opening_stock") or "0"),
            )
            seen_skus.add(sku)
            parsed_payloads.append(p)
        except Exception as exc:
            errors.append(f"Row {idx}: {exc}")

    if errors:
        return BulkImportResult(imported_count=0, skipped_count=len(rows), errors=errors)

    for payload in parsed_payloads:
        create_product(session, tenant_id=tenant_id, actor_user_id=actor_user_id, payload=payload)
    return BulkImportResult(imported_count=len(parsed_payloads), skipped_count=0, errors=[])


# ---------------------------------------------------------------------------
# Warehouses, Locations, Balances, Adjustments & Transfers
# ---------------------------------------------------------------------------


def create_warehouse(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: WarehouseCreate
) -> Warehouse:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(Warehouse.id).where(Warehouse.tenant_id == tenant_id, Warehouse.code == code)
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="WAREHOUSE_EXISTS",
            message=f"Warehouse code '{code}' already exists.",
            status_code=409,
        )
    if payload.is_default:
        existing_defs = (
            session.execute(
                select(Warehouse).where(
                    Warehouse.tenant_id == tenant_id, Warehouse.is_default.is_(True)
                )
            )
            .scalars()
            .all()
        )
        for old in existing_defs:
            old.is_default = False
    wh = Warehouse(
        tenant_id=tenant_id,
        code=code,
        name=payload.name.strip(),
        address=payload.address,
        contact_phone=payload.contact_phone,
        is_default=payload.is_default,
        is_active=True,
    )
    session.add(wh)
    session.flush()
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="warehouse.created",
        resource_type="warehouse",
        resource_id=str(wh.id),
    )
    session.refresh(wh)
    session.commit()
    return wh


def list_warehouses(session: Session, tenant_id: uuid.UUID) -> list[Warehouse]:
    return list(
        session.execute(
            select(Warehouse)
            .where(Warehouse.tenant_id == tenant_id)
            .order_by(Warehouse.is_default.desc(), Warehouse.name.asc())
        )
        .scalars()
        .all()
    )


def get_warehouse(session: Session, tenant_id: uuid.UUID, warehouse_id: uuid.UUID) -> Warehouse:
    wh = session.get(Warehouse, warehouse_id)
    if wh is None or wh.tenant_id != tenant_id:
        raise AppError(code="WAREHOUSE_NOT_FOUND", message="Warehouse not found.", status_code=404)
    return wh


def update_warehouse(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    payload: WarehouseUpdate,
) -> Warehouse:
    wh = get_warehouse(session, tenant_id, warehouse_id)
    if payload.is_default:
        for old in (
            session.execute(
                select(Warehouse).where(
                    Warehouse.tenant_id == tenant_id, Warehouse.is_default.is_(True)
                )
            )
            .scalars()
            .all()
        ):
            old.is_default = False
    for f in ("name", "address", "contact_phone", "is_default", "is_active"):
        val = getattr(payload, f)
        if val is not None:
            setattr(wh, f, val)
    session.flush()
    session.refresh(wh)
    session.commit()
    return wh


def add_warehouse_location(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    warehouse_id: uuid.UUID,
    payload: WarehouseLocationCreate,
) -> WarehouseLocation:
    get_warehouse(session, tenant_id, warehouse_id)
    loc = WarehouseLocation(
        tenant_id=tenant_id,
        warehouse_id=warehouse_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
    )
    session.add(loc)
    try:
        session.flush()
    except IntegrityError as exc:
        raise AppError(
            code="LOCATION_EXISTS",
            message="Location code already exists in warehouse.",
            status_code=409,
        ) from exc
    session.refresh(loc)
    session.commit()
    return loc


def list_inventory_balances(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    low_stock_only: bool = False,
) -> list[InventoryBalanceOut]:
    stmt = (
        select(InventoryBalance, Product, Warehouse, ProductVariant)
        .join(Product, Product.id == InventoryBalance.product_id)
        .join(Warehouse, Warehouse.id == InventoryBalance.warehouse_id)
        .outerjoin(ProductVariant, ProductVariant.id == InventoryBalance.variant_id)
        .where(InventoryBalance.tenant_id == tenant_id)
    )
    if warehouse_id:
        stmt = stmt.where(InventoryBalance.warehouse_id == warehouse_id)
    if product_id:
        stmt = stmt.where(InventoryBalance.product_id == product_id)
    if low_stock_only:
        stmt = stmt.where(InventoryBalance.on_hand_qty <= Product.min_stock_level)

    rows = session.execute(stmt.order_by(Product.name.asc())).all()
    return [
        InventoryBalanceOut(
            id=bal.id,
            warehouse_id=wh.id,
            warehouse_name=wh.name,
            product_id=prod.id,
            product_sku=prod.sku,
            product_name=prod.name,
            variant_id=var.id if var else None,
            variant_sku=var.sku if var else None,
            on_hand_qty=bal.on_hand_qty,
            reserved_qty=bal.reserved_qty,
            available_qty=round_money(bal.on_hand_qty - bal.reserved_qty),
            avg_unit_cost=bal.avg_unit_cost,
            stock_value=round_money(bal.on_hand_qty * bal.avg_unit_cost),
            min_stock_level=prod.min_stock_level,
        )
        for bal, prod, wh, var in rows
    ]


def list_inventory_movements(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[InventoryMovement], int]:
    stmt = select(InventoryMovement).where(InventoryMovement.tenant_id == tenant_id)
    if product_id:
        stmt = stmt.where(InventoryMovement.product_id == product_id)
    if warehouse_id:
        stmt = stmt.where(InventoryMovement.warehouse_id == warehouse_id)
    total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = list(
        session.execute(
            stmt.order_by(InventoryMovement.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return rows, total


def create_stock_adjustment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: StockAdjustmentRequest,
) -> InventoryMovement:
    get_warehouse(session, tenant_id, payload.warehouse_id)
    prod = session.get(Product, payload.product_id)
    if prod is None or prod.tenant_id != tenant_id:
        raise AppError(code="PRODUCT_NOT_FOUND", message="Product not found.", status_code=404)
    if not prod.track_inventory:
        raise AppError(
            code="NON_STOCK_PRODUCT",
            message="Inventory adjustments only apply to stock-tracked products.",
            status_code=400,
        )
    mov = record_stock_movement(
        session,
        tenant_id=tenant_id,
        warehouse_id=payload.warehouse_id,
        product=prod,
        variant_id=payload.variant_id,
        movement_type=payload.movement_type,
        quantity_delta=payload.quantity_delta,
        unit_cost=payload.unit_cost,
        reference_type="adjustment",
        idempotency_key=payload.idempotency_key,
        notes=payload.notes,
        performed_by=actor_user_id,
    )
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="inventory.adjusted",
        resource_type="inventory_movement",
        resource_id=str(mov.id),
        metadata={"sku": prod.sku, "delta": str(payload.quantity_delta)},
    )
    session.refresh(mov)
    session.commit()
    return mov


def _assemble_transfer(session: Session, tr: StockTransfer) -> StockTransferOut:
    items = list(
        session.execute(select(StockTransferItem).where(StockTransferItem.transfer_id == tr.id))
        .scalars()
        .all()
    )
    return StockTransferOut(
        id=tr.id,
        transfer_number=tr.transfer_number,
        source_warehouse_id=tr.source_warehouse_id,
        destination_warehouse_id=tr.destination_warehouse_id,
        status=tr.status,
        notes=tr.notes,
        dispatched_at=tr.dispatched_at,
        received_at=tr.received_at,
        created_at=tr.created_at,
        items=[StockTransferItemOut.model_validate(i) for i in items],
    )


def create_stock_transfer(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: StockTransferCreate,
) -> StockTransferOut:
    if payload.source_warehouse_id == payload.destination_warehouse_id:
        raise AppError(
            code="SAME_WAREHOUSE",
            message="Source and destination warehouses must be different.",
            status_code=400,
        )
    get_warehouse(session, tenant_id, payload.source_warehouse_id)
    get_warehouse(session, tenant_id, payload.destination_warehouse_id)

    tr_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="stock_transfer", prefix="TRF"
    )
    tr = StockTransfer(
        tenant_id=tenant_id,
        transfer_number=tr_num,
        source_warehouse_id=payload.source_warehouse_id,
        destination_warehouse_id=payload.destination_warehouse_id,
        status="draft",
        notes=payload.notes,
        created_by=actor_user_id,
    )
    session.add(tr)
    session.flush()

    for line in payload.items:
        prod = session.get(Product, line.product_id)
        if prod is None or prod.tenant_id != tenant_id:
            raise AppError(code="PRODUCT_NOT_FOUND", message="Product not found.", status_code=404)
        session.add(
            StockTransferItem(
                tenant_id=tenant_id,
                transfer_id=tr.id,
                product_id=line.product_id,
                variant_id=line.variant_id,
                quantity=round_money(line.quantity),
                unit_cost=prod.purchase_price,
            )
        )
    session.flush()

    if payload.auto_complete:
        _dispatch_transfer_internal(session, tr, actor_user_id=actor_user_id)
        _receive_transfer_internal(session, tr, actor_user_id=actor_user_id)

    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="transfer.created",
        resource_type="stock_transfer",
        resource_id=str(tr.id),
    )
    out = _assemble_transfer(session, tr)
    session.commit()
    return out


def _dispatch_transfer_internal(
    session: Session, tr: StockTransfer, *, actor_user_id: uuid.UUID
) -> None:
    items = (
        session.execute(select(StockTransferItem).where(StockTransferItem.transfer_id == tr.id))
        .scalars()
        .all()
    )
    for item in items:
        prod = session.get(Product, item.product_id)
        assert prod is not None
        mov = record_stock_movement(
            session,
            tenant_id=tr.tenant_id,
            warehouse_id=tr.source_warehouse_id,
            product=prod,
            variant_id=item.variant_id,
            movement_type="warehouse_transfer_out",
            quantity_delta=-item.quantity,
            reference_type="stock_transfer",
            reference_id=str(tr.id),
            notes=f"Transfer dispatch {tr.transfer_number}",
            performed_by=actor_user_id,
        )
        item.unit_cost = mov.unit_cost
    tr.status = "dispatched"
    tr.dispatched_at = _utc_now()
    session.flush()


def _receive_transfer_internal(
    session: Session, tr: StockTransfer, *, actor_user_id: uuid.UUID
) -> None:
    items = (
        session.execute(select(StockTransferItem).where(StockTransferItem.transfer_id == tr.id))
        .scalars()
        .all()
    )
    for item in items:
        prod = session.get(Product, item.product_id)
        assert prod is not None
        record_stock_movement(
            session,
            tenant_id=tr.tenant_id,
            warehouse_id=tr.destination_warehouse_id,
            product=prod,
            variant_id=item.variant_id,
            movement_type="warehouse_transfer_in",
            quantity_delta=item.quantity,
            unit_cost=item.unit_cost,
            reference_type="stock_transfer",
            reference_id=str(tr.id),
            notes=f"Transfer receipt {tr.transfer_number}",
            performed_by=actor_user_id,
        )
    tr.status = "received"
    tr.received_at = _utc_now()
    session.flush()


def transition_stock_transfer(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    transfer_id: uuid.UUID,
    action: str,
) -> StockTransferOut:
    tr = session.execute(
        select(StockTransfer)
        .where(StockTransfer.id == transfer_id, StockTransfer.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if tr is None:
        raise AppError(code="TRANSFER_NOT_FOUND", message="Transfer not found.", status_code=404)

    if action == "submit" and tr.status == "draft":
        tr.status = "submitted"
    elif action == "approve" and tr.status in ("draft", "submitted"):
        tr.status = "approved"
        tr.approved_by = actor_user_id
    elif action == "dispatch" and tr.status in ("approved", "submitted", "draft"):
        _dispatch_transfer_internal(session, tr, actor_user_id=actor_user_id)
    elif action == "receive" and tr.status == "dispatched":
        _receive_transfer_internal(session, tr, actor_user_id=actor_user_id)
    elif action == "cancel" and tr.status in ("draft", "submitted", "approved"):
        tr.status = "cancelled"
    else:
        raise AppError(
            code="INVALID_TRANSFER_TRANSITION",
            message=f"Cannot '{action}' transfer in status '{tr.status}'.",
            status_code=409,
        )
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action=f"transfer.{action}",
        resource_type="stock_transfer",
        resource_id=str(tr.id),
    )
    out = _assemble_transfer(session, tr)
    session.commit()
    return out


def list_stock_transfers(session: Session, tenant_id: uuid.UUID) -> list[StockTransferOut]:
    trs = (
        session.execute(
            select(StockTransfer)
            .where(StockTransfer.tenant_id == tenant_id)
            .order_by(StockTransfer.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_assemble_transfer(session, t) for t in trs]


def get_low_stock_summary(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    balances = list_inventory_balances(session, tenant_id=tenant_id)
    low = [b for b in balances if b.on_hand_qty > ZERO and b.on_hand_qty <= b.min_stock_level]
    out_of_stock = [b for b in balances if b.on_hand_qty <= ZERO]
    return {
        "low_stock": [b.model_dump() for b in low],
        "out_of_stock": [b.model_dump() for b in out_of_stock],
    }
