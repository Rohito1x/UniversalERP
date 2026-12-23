"""Pydantic v2 schemas for Phase 3 business onboarding, documents, and verification."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

CONFIGURABLE_BUSINESS_TYPES: tuple[dict[str, str], ...] = (
    {"code": "sole_proprietorship", "label": "Sole Proprietorship"},
    {"code": "partnership", "label": "Partnership"},
    {"code": "private_limited", "label": "Private Limited Company"},
    {"code": "public_limited", "label": "Public Limited Company"},
    {"code": "non_profit", "label": "Non-Profit Organization"},
    {"code": "other", "label": "Other"},
)

ApplicationStatus = Literal[
    "draft",
    "submitted",
    "under_review",
    "additional_information_required",
    "approved",
    "rejected",
    "suspended",
]


class CountryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    iso_code: str
    name: str
    currency_code: str
    default_timezone: str
    tax_schema: dict[str, Any]


class ProvinceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    country_id: uuid.UUID
    code: str
    name: str


class DistrictOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    province_id: uuid.UUID
    name: str


class MunicipalityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    district_id: uuid.UUID
    name: str
    municipality_type: str


class IndustryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    slug: str
    name: str
    description: str | None
    default_modules: list[str]


class ReferenceDataResponse(BaseModel):
    countries: list[CountryOut]
    provinces: list[ProvinceOut]
    districts: list[DistrictOut]
    municipalities: list[MunicipalityOut]
    industries: list[IndustryOut]
    business_types: list[dict[str, str]]


class OwnerInformationInput(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=40)
    designation: str | None = Field(default=None, max_length=120)
    contact_address: str | None = Field(default=None, max_length=400)


class BusinessInformationInput(BaseModel):
    legal_name: str = Field(min_length=2, max_length=250)
    trading_name: str | None = Field(default=None, max_length=250)
    registration_number: str | None = Field(default=None, max_length=120)
    business_type: str = Field(min_length=2, max_length=64)
    country_id: uuid.UUID
    province_id: uuid.UUID | None = None
    district_id: uuid.UUID | None = None
    municipality_id: uuid.UUID | None = None
    ward_number: str | None = Field(default=None, max_length=20)
    street_address: str | None = Field(default=None, max_length=300)
    postal_code: str | None = Field(default=None, max_length=32)
    business_phone: str | None = Field(default=None, max_length=40)
    business_email: EmailStr | None = None
    website: str | None = Field(default=None, max_length=300)
    establishment_date: date | None = None
    employee_count: int | None = Field(default=None, ge=0, le=1_000_000)
    branch_count: int | None = Field(default=None, ge=1, le=50_000)
    primary_industry_id: uuid.UUID | None = None
    industry_ids: list[uuid.UUID] = Field(default_factory=list)
    business_category: str | None = Field(default=None, max_length=150)


class TaxInformationInput(BaseModel):
    tax_identifier_type: str | None = Field(default=None, max_length=64)
    pan_number: str | None = Field(default=None, max_length=64)
    vat_number: str | None = Field(default=None, max_length=64)
    is_vat_registered: bool = False
    company_registration_number: str | None = Field(default=None, max_length=120)
    firm_registration_details: str | None = Field(default=None, max_length=300)
    registration_authority: str | None = Field(default=None, max_length=200)
    registration_date: date | None = None
    industry_license_details: str | None = Field(default=None, max_length=300)
    additional_identifiers: dict[str, Any] = Field(default_factory=dict)


class BusinessSettingsInput(BaseModel):
    currency: str = Field(default="NPR", min_length=3, max_length=3)
    timezone: str = Field(default="Asia/Kathmandu", min_length=1, max_length=64)
    fiscal_year: str | None = Field(default=None, max_length=40)
    language: str = Field(default="en", min_length=2, max_length=16)
    invoice_prefix: str = Field(default="INV", min_length=1, max_length=24)
    invoice_numbering_preferences: dict[str, Any] = Field(default_factory=dict)
    default_tax_configuration: dict[str, Any] = Field(default_factory=dict)
    default_payment_methods: list[str] = Field(default_factory=list)
    working_hours: dict[str, Any] = Field(default_factory=dict)
    branch_configuration: dict[str, Any] = Field(default_factory=dict)


class CreateApplicationRequest(BaseModel):
    legal_name: str = Field(min_length=2, max_length=250)
    country_id: uuid.UUID
    business_type: str = Field(default="private_limited", min_length=2, max_length=64)
    primary_industry_id: uuid.UUID | None = None
    owner_information: OwnerInformationInput | None = None


class UpdateApplicationDraftRequest(BaseModel):
    current_step: int | None = Field(default=None, ge=1, le=7)
    owner_information: OwnerInformationInput | None = None
    business_information: BusinessInformationInput | None = None
    tax_information: TaxInformationInput | None = None
    settings: BusinessSettingsInput | None = None


class LogoResponse(BaseModel):
    id: uuid.UUID
    mime_type: str
    file_size: int
    width: int
    height: int
    sha256_hex: str
    scan_status: str
    uploaded_at: datetime
    is_active: bool
    preview_url: str


class DocumentRequirementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    country_id: uuid.UUID
    industry_id: uuid.UUID | None
    business_type: str | None
    document_type: str
    display_name: str
    is_required: bool
    validity_rules: dict[str, Any]
    is_active: bool


class CreateDocumentRequirementRequest(BaseModel):
    country_id: uuid.UUID
    industry_id: uuid.UUID | None = None
    business_type: str | None = Field(default=None, max_length=64)
    document_type: str = Field(min_length=2, max_length=64)
    display_name: str = Field(min_length=2, max_length=200)
    is_required: bool = True
    validity_rules: dict[str, Any] = Field(default_factory=dict)


class DocumentResponse(BaseModel):
    id: uuid.UUID
    document_type: str
    document_number: str | None
    issuing_authority: str | None
    issue_date: date | None
    expiry_date: date | None
    original_filename: str
    mime_type: str
    file_size: int
    scan_status: str
    verification_status: str
    rejection_reason: str | None
    replaces_document_id: uuid.UUID | None
    is_current: bool
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    download_url: str


class VerificationHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    previous_status: str | None
    new_status: str
    action: str
    comments: str | None
    performed_by: uuid.UUID | None
    created_at: datetime


class BusinessProfileOut(BaseModel):
    id: uuid.UUID
    legal_name: str
    trading_name: str | None
    registration_number: str | None
    business_type: str
    country_id: uuid.UUID
    province_id: uuid.UUID | None
    district_id: uuid.UUID | None
    municipality_id: uuid.UUID | None
    ward_number: str | None
    street_address: str | None
    postal_code: str | None
    business_phone: str | None
    business_email: str | None
    website: str | None
    establishment_date: date | None
    employee_count: int | None
    branch_count: int | None
    industry_information: dict[str, Any]


class BusinessTaxProfileOut(BaseModel):
    id: uuid.UUID
    country_id: uuid.UUID
    tax_identifier_type: str | None
    pan_number: str | None
    vat_number: str | None
    is_vat_registered: bool
    registration_status: str
    tax_configuration: dict[str, Any]


class BusinessSettingsOut(BaseModel):
    id: uuid.UUID
    currency: str
    timezone: str
    fiscal_year: str | None
    language: str
    invoice_prefix: str
    invoice_numbering_preferences: dict[str, Any]
    default_tax_configuration: dict[str, Any]
    default_payment_methods: list[str]
    working_hours: dict[str, Any]
    branch_configuration: dict[str, Any]


class OnboardingApplicationResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    tenant_status: str
    owner_user_id: uuid.UUID
    application_status: str
    current_step: int
    owner_information: dict[str, Any]
    business_profile: BusinessProfileOut | None
    tax_profile: BusinessTaxProfileOut | None
    settings: BusinessSettingsOut | None
    logo: LogoResponse | None
    documents: list[DocumentResponse]
    requirements: list[DocumentRequirementOut]
    missing_items: list[str]
    submitted_at: datetime | None
    reviewed_at: datetime | None
    approved_at: datetime | None
    rejected_at: datetime | None
    activated_at: datetime | None
    rejection_reason: str | None
    created_at: datetime
    updated_at: datetime


class OnboardingStatusResponse(BaseModel):
    application_id: uuid.UUID
    tenant_id: uuid.UUID
    tenant_status: str
    application_status: str
    submitted_at: datetime | None
    approved_at: datetime | None
    rejected_at: datetime | None
    activated_at: datetime | None
    rejection_reason: str | None
    has_logo: bool
    missing_items: list[str]
    documents: list[DocumentResponse]
    verification_history: list[VerificationHistoryOut]
    workspace_ready: bool


class AdminApplicationListItem(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    legal_name: str
    business_type: str
    country_iso: str | None
    application_status: str
    has_logo: bool
    submitted_at: datetime | None
    created_at: datetime


class AdminApplicationListResponse(BaseModel):
    items: list[AdminApplicationListItem]
    total: int
    page: int
    page_size: int


class AdminApplicationDetailResponse(OnboardingApplicationResponse):
    internal_notes: str | None
    verification_history: list[VerificationHistoryOut]


class AdminReasonRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)


class AdminInfoRequest(BaseModel):
    comments: str = Field(min_length=5, max_length=1000)


class AdminApproveRequest(BaseModel):
    comments: str | None = Field(default=None, max_length=1000)


class AdminNoteRequest(BaseModel):
    note: str = Field(min_length=2, max_length=2000)
