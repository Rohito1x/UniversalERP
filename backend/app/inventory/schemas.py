"""Pydantic v2 schemas for products, variants, warehouses, inventory ledger & transfers."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ProductType = Literal["physical", "service", "digital"]
CostingMethod = Literal["weighted_average", "fifo"]
ProductStatus = Literal["active", "inactive", "archived"]


class UnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    allow_decimal: bool
    is_active: bool


class UnitCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=24)
    name: str = Field(..., min_length=1, max_length=80)
    allow_decimal: bool = False


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    description: str | None
    is_active: bool


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    parent_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=300)


class BrandOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    is_active: bool


class BrandCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)


class ProductVariantCreate(BaseModel):
    sku: str = Field(..., min_length=1, max_length=64)
    barcode: str | None = Field(default=None, max_length=64)
    variant_name: str = Field(..., min_length=1, max_length=160)
    attributes: dict[str, Any] = Field(default_factory=dict)
    purchase_price: Decimal | None = Field(default=None, ge=0)
    selling_price: Decimal | None = Field(default=None, ge=0)
    wholesale_price: Decimal | None = Field(default=None, ge=0)
    min_selling_price: Decimal | None = Field(default=None, ge=0)


class ProductVariantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    product_id: uuid.UUID
    sku: str
    barcode: str | None
    variant_name: str
    attributes: dict[str, Any]
    purchase_price: Decimal | None
    selling_price: Decimal | None
    wholesale_price: Decimal | None
    min_selling_price: Decimal | None
    is_active: bool


class ProductCreate(BaseModel):
    sku: str = Field(..., min_length=1, max_length=64)
    barcode: str | None = Field(default=None, max_length=64)
    name: str = Field(..., min_length=1, max_length=200)
    description: str | None = None
    product_type: ProductType = "physical"
    category_id: uuid.UUID | None = None
    brand_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = None
    purchase_price: Decimal = Field(default=Decimal("0"), ge=0)
    selling_price: Decimal = Field(default=Decimal("0"), ge=0)
    wholesale_price: Decimal | None = Field(default=None, ge=0)
    min_selling_price: Decimal | None = Field(default=None, ge=0)
    tax_category: str = Field(default="standard", max_length=40)
    tax_rate: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    tax_inclusive: bool = False
    costing_method: CostingMethod = "weighted_average"
    track_inventory: bool = True
    allow_negative_stock: bool = False
    min_stock_level: Decimal = Field(default=Decimal("0"), ge=0)
    max_stock_level: Decimal | None = Field(default=None, ge=0)
    attributes_schema: dict[str, Any] = Field(default_factory=dict)
    opening_stock: Decimal = Field(default=Decimal("0"), ge=0)
    opening_warehouse_id: uuid.UUID | None = None
    variants: list[ProductVariantCreate] = Field(default_factory=list)


class ProductUpdate(BaseModel):
    barcode: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    category_id: uuid.UUID | None = None
    brand_id: uuid.UUID | None = None
    unit_id: uuid.UUID | None = None
    purchase_price: Decimal | None = Field(default=None, ge=0)
    selling_price: Decimal | None = Field(default=None, ge=0)
    wholesale_price: Decimal | None = Field(default=None, ge=0)
    min_selling_price: Decimal | None = Field(default=None, ge=0)
    tax_category: str | None = Field(default=None, max_length=40)
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)
    tax_inclusive: bool | None = None
    costing_method: CostingMethod | None = None
    allow_negative_stock: bool | None = None
    min_stock_level: Decimal | None = Field(default=None, ge=0)
    max_stock_level: Decimal | None = Field(default=None, ge=0)
    status: ProductStatus | None = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    sku: str
    barcode: str | None
    name: str
    description: str | None
    product_type: str
    category_id: uuid.UUID | None
    brand_id: uuid.UUID | None
    unit_id: uuid.UUID | None
    purchase_price: Decimal
    selling_price: Decimal
    wholesale_price: Decimal | None
    min_selling_price: Decimal | None
    tax_category: str
    tax_rate: Decimal
    tax_inclusive: bool
    costing_method: str
    track_inventory: bool
    allow_negative_stock: bool
    min_stock_level: Decimal
    max_stock_level: Decimal | None
    attributes_schema: dict[str, Any]
    status: str
    created_at: datetime
    updated_at: datetime
    variants: list[ProductVariantOut] = Field(default_factory=list)
    total_on_hand: Decimal = Decimal("0")


class WarehouseCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=160)
    address: str | None = Field(default=None, max_length=300)
    contact_phone: str | None = Field(default=None, max_length=40)
    is_default: bool = False


class WarehouseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    address: str | None = Field(default=None, max_length=300)
    contact_phone: str | None = Field(default=None, max_length=40)
    is_default: bool | None = None
    is_active: bool | None = None


class WarehouseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    address: str | None
    contact_phone: str | None
    is_default: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class WarehouseLocationCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)


class WarehouseLocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    warehouse_id: uuid.UUID
    code: str
    name: str
    is_active: bool


class InventoryBalanceOut(BaseModel):
    id: uuid.UUID
    warehouse_id: uuid.UUID
    warehouse_name: str
    product_id: uuid.UUID
    product_sku: str
    product_name: str
    variant_id: uuid.UUID | None
    variant_sku: str | None
    on_hand_qty: Decimal
    reserved_qty: Decimal
    available_qty: Decimal
    avg_unit_cost: Decimal
    stock_value: Decimal
    min_stock_level: Decimal


class InventoryMovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    variant_id: uuid.UUID | None
    movement_type: str
    quantity_delta: Decimal
    unit_cost: Decimal
    total_cost: Decimal
    balance_after: Decimal
    reference_type: str | None
    reference_id: str | None
    notes: str | None
    performed_by: uuid.UUID | None
    created_at: datetime


class StockAdjustmentRequest(BaseModel):
    warehouse_id: uuid.UUID
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    quantity_delta: Decimal = Field(..., description="Positive addition or negative reduction")
    unit_cost: Decimal | None = Field(default=None, ge=0)
    movement_type: Literal["opening_balance", "stock_adjustment", "damaged_stock"] = (
        "stock_adjustment"
    )
    notes: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, max_length=120)


class StockTransferItemIn(BaseModel):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    quantity: Decimal = Field(..., gt=0)


class StockTransferCreate(BaseModel):
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    items: list[StockTransferItemIn] = Field(..., min_length=1)
    notes: str | None = Field(default=None, max_length=500)
    auto_complete: bool = Field(
        default=False,
        description="If false, creates a draft transfer following submit/approve/dispatch/receive.",
    )


class StockTransferItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    product_id: uuid.UUID
    variant_id: uuid.UUID | None
    quantity: Decimal
    unit_cost: Decimal


class StockTransferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    transfer_number: str
    source_warehouse_id: uuid.UUID
    destination_warehouse_id: uuid.UUID
    status: str
    notes: str | None
    dispatched_at: datetime | None
    received_at: datetime | None
    created_at: datetime
    items: list[StockTransferItemOut] = Field(default_factory=list)


class BulkImportResult(BaseModel):
    imported_count: int
    skipped_count: int
    errors: list[str] = Field(default_factory=list)


class PaginatedResponse(BaseModel):
    items: list[Any]
    total: int
    page: int
    page_size: int
