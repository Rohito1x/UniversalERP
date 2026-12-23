"""Pydantic v2 schemas for customers, suppliers, addresses & operational payment records."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

CustomerType = Literal["individual", "business"]
PartyStatus = Literal["active", "inactive", "blocked"]


class AddressIn(BaseModel):
    address_type: Literal["billing", "shipping"]
    street_address: str = Field(..., min_length=1, max_length=300)
    city: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=32)
    country: str | None = Field(default=None, max_length=80)


class AddressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    address_type: str
    street_address: str
    city: str | None
    postal_code: str | None
    country: str | None


class CustomerCreate(BaseModel):
    customer_code: str | None = Field(default=None, max_length=48)
    customer_type: CustomerType = "individual"
    full_name: str = Field(..., min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    alternate_phone: str | None = Field(default=None, max_length=40)
    country: str | None = Field(default="Nepal", max_length=80)
    province: str | None = Field(default=None, max_length=120)
    district: str | None = Field(default=None, max_length=120)
    municipality: str | None = Field(default=None, max_length=150)
    tax_identifier: str | None = Field(default=None, max_length=64)
    credit_limit: Decimal = Field(default=Decimal("0"), ge=0)
    payment_terms_days: int = Field(default=0, ge=0, le=365)
    opening_balance: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = None
    addresses: list[AddressIn] = Field(default_factory=list)


class CustomerUpdate(BaseModel):
    customer_type: CustomerType | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    alternate_phone: str | None = Field(default=None, max_length=40)
    country: str | None = Field(default=None, max_length=80)
    province: str | None = Field(default=None, max_length=120)
    district: str | None = Field(default=None, max_length=120)
    municipality: str | None = Field(default=None, max_length=150)
    tax_identifier: str | None = Field(default=None, max_length=64)
    credit_limit: Decimal | None = Field(default=None, ge=0)
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    notes: str | None = None
    status: PartyStatus | None = None


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    customer_code: str
    customer_type: str
    full_name: str
    contact_person: str | None
    email: str | None
    phone: str | None
    alternate_phone: str | None
    country: str | None
    province: str | None
    district: str | None
    municipality: str | None
    tax_identifier: str | None
    credit_limit: Decimal
    payment_terms_days: int
    opening_balance: Decimal
    notes: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    outstanding_balance: Decimal = Decimal("0")
    duplicate_warnings: list[str] = Field(default_factory=list)
    addresses: list[AddressOut] = Field(default_factory=list)


class SupplierCreate(BaseModel):
    supplier_code: str | None = Field(default=None, max_length=48)
    business_name: str = Field(..., min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=300)
    country: str | None = Field(default="Nepal", max_length=80)
    tax_identifier: str | None = Field(default=None, max_length=64)
    payment_terms_days: int = Field(default=0, ge=0, le=365)
    opening_balance: Decimal = Field(default=Decimal("0"), ge=0)
    notes: str | None = None


class SupplierUpdate(BaseModel):
    business_name: str | None = Field(default=None, min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=300)
    country: str | None = Field(default=None, max_length=80)
    tax_identifier: str | None = Field(default=None, max_length=64)
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    notes: str | None = None
    status: PartyStatus | None = None


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    supplier_code: str
    business_name: str
    contact_person: str | None
    email: str | None
    phone: str | None
    address: str | None
    country: str | None
    tax_identifier: str | None
    payment_terms_days: int
    opening_balance: Decimal
    notes: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    outstanding_payable: Decimal = Decimal("0")


class RecordPaymentRequest(BaseModel):
    amount: Decimal = Field(..., gt=0)
    payment_method: str = Field(default="cash", max_length=40)
    payment_date: date | None = None
    notes: str | None = Field(default=None, max_length=400)
