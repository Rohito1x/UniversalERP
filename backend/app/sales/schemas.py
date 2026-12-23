"""Pydantic v2 schemas for quotations, orders, sales documents & sales returns."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SalesDocType = Literal["sales_order", "proforma_invoice", "sales_invoice", "delivery_note"]
QuotationStatus = Literal["draft", "sent", "viewed", "accepted", "rejected", "expired", "converted"]
OrderStatus = Literal["draft", "confirmed", "processing", "fulfilled", "cancelled"]


class SalesLineIn(BaseModel):
    product_id: uuid.UUID
    variant_id: uuid.UUID | None = None
    quantity: Decimal = Field(..., gt=0)
    unit_price: Decimal | None = Field(default=None, ge=0)
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0)
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)


class SalesLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    product_id: uuid.UUID
    variant_id: uuid.UUID | None
    product_name_snapshot: str
    sku_snapshot: str
    quantity: Decimal
    unit_price: Decimal
    discount_amount: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    line_total: Decimal


class QuotationCreate(BaseModel):
    customer_id: uuid.UUID
    quotation_date: date | None = None
    valid_until: date | None = None
    tax_inclusive: bool = False
    notes: str | None = None
    items: list[SalesLineIn] = Field(..., min_length=1)


class QuotationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    quotation_number: str
    customer_id: uuid.UUID
    quotation_date: date
    valid_until: date | None
    tax_inclusive: bool
    subtotal: Decimal
    discount_total: Decimal
    tax_total: Decimal
    grand_total: Decimal
    status: str
    converted_order_id: uuid.UUID | None
    notes: str | None
    created_at: datetime
    items: list[SalesLineOut] = Field(default_factory=list)


class OrderCreate(BaseModel):
    customer_id: uuid.UUID
    warehouse_id: uuid.UUID | None = None
    order_date: date | None = None
    tax_inclusive: bool = False
    notes: str | None = None
    items: list[SalesLineIn] = Field(..., min_length=1)


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    quotation_id: uuid.UUID | None
    warehouse_id: uuid.UUID | None
    order_date: date
    tax_inclusive: bool
    subtotal: Decimal
    discount_total: Decimal
    tax_total: Decimal
    grand_total: Decimal
    status: str
    notes: str | None
    created_at: datetime
    items: list[SalesLineOut] = Field(default_factory=list)


class SalesDocumentCreate(BaseModel):
    document_type: SalesDocType = "sales_invoice"
    customer_id: uuid.UUID
    warehouse_id: uuid.UUID | None = None
    order_id: uuid.UUID | None = None
    document_date: date | None = None
    tax_inclusive: bool = False
    is_credit_sale: bool = False
    payment_method: str = Field(default="cash", max_length=40)
    paid_amount: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)
    confirm_immediately: bool = False
    items: list[SalesLineIn] = Field(..., min_length=1)


class SalesDocumentItemOut(SalesLineOut):
    returned_qty: Decimal
    unit_cost_snapshot: Decimal


class SalesDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    document_number: str
    document_type: str
    customer_id: uuid.UUID
    warehouse_id: uuid.UUID | None
    order_id: uuid.UUID | None
    document_date: date
    tax_inclusive: bool
    is_credit_sale: bool
    payment_method: str
    subtotal: Decimal
    discount_total: Decimal
    tax_total: Decimal
    grand_total: Decimal
    paid_amount: Decimal
    balance_due: Decimal
    status: str
    notes: str | None
    confirmed_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
    items: list[SalesDocumentItemOut] = Field(default_factory=list)


class SalesReturnItemIn(BaseModel):
    sales_item_id: uuid.UUID
    quantity: Decimal = Field(..., gt=0)


class SalesReturnCreate(BaseModel):
    warehouse_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=500)
    items: list[SalesReturnItemIn] = Field(..., min_length=1)


class SalesReturnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    return_number: str
    sales_document_id: uuid.UUID
    customer_id: uuid.UUID
    warehouse_id: uuid.UUID | None
    total_refund_amount: Decimal
    tax_total: Decimal
    reason: str | None
    created_at: datetime


class UpdateStatusRequest(BaseModel):
    status: str = Field(..., min_length=2, max_length=32)
