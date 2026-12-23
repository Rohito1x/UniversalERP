"""Pydantic v2 schemas for purchase documents, goods receipts (GRN), and purchase returns."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PurchaseDocType = Literal["purchase_requisition", "purchase_order", "purchase_invoice"]


class PurchaseLineIn(BaseModel):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    quantity: Decimal = Field(..., gt=0)
    unit_price: Decimal | None = Field(default=None, ge=0)
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0)
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)


class PurchaseDocumentCreate(BaseModel):
    document_type: PurchaseDocType = "purchase_order"
    supplier_id: uuid.UUID
    warehouse_id: uuid.UUID | None = None
    document_date: date | None = None
    tax_inclusive: bool = False
    notes: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)
    items: list[PurchaseLineIn] = Field(..., min_length=1)


class PurchaseItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    product_id: uuid.UUID
    variant_id: uuid.UUID | None
    product_name_snapshot: str
    sku_snapshot: str
    quantity: Decimal
    received_qty: Decimal
    returned_qty: Decimal
    unit_price: Decimal
    discount_amount: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    line_total: Decimal


class PurchaseDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    document_number: str
    document_type: str
    supplier_id: uuid.UUID
    warehouse_id: uuid.UUID | None
    document_date: date
    tax_inclusive: bool
    subtotal: Decimal
    discount_total: Decimal
    tax_total: Decimal
    grand_total: Decimal
    paid_amount: Decimal
    balance_due: Decimal
    status: str
    notes: str | None
    confirmed_at: datetime | None
    created_at: datetime
    items: list[PurchaseItemOut] = Field(default_factory=list)


class GoodsReceiptItemIn(BaseModel):
    purchase_item_id: uuid.UUID
    quantity_received: Decimal = Field(..., gt=0)
    unit_cost: Decimal | None = Field(default=None, ge=0)


class GoodsReceiptCreate(BaseModel):
    warehouse_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=500)
    items: list[GoodsReceiptItemIn] = Field(..., min_length=1)


class GoodsReceiptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    grn_number: str
    purchase_document_id: uuid.UUID
    warehouse_id: uuid.UUID
    notes: str | None
    received_at: datetime


class PurchaseReturnItemIn(BaseModel):
    purchase_item_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)


class PurchaseReturnCreate(BaseModel):
    warehouse_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=500)
    items: list[PurchaseReturnItemIn] = Field(..., min_length=1)


class PurchaseReturnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    return_number: str
    purchase_document_id: uuid.UUID
    supplier_id: uuid.UUID
    warehouse_id: uuid.UUID
    total_amount: Decimal
    reason: str | None
    created_at: datetime
