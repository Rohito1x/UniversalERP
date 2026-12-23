"""Pydantic v2 schemas for Industry Platform Registry & Access Control APIs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class PlatformSummaryOut(BaseModel):
    id: uuid.UUID
    platform_code: str
    platform_name: str
    description: str
    icon: str
    industry_id: uuid.UUID | None = None
    dashboard_route: str
    theme_accent: str | None = None
    is_active: bool
    sort_order: int = 100
    configuration: dict[str, Any] = Field(default_factory=dict)


class UserPlatformMembershipOut(BaseModel):
    tenant_id: uuid.UUID
    tenant_name: str
    tenant_slug: str
    tenant_status: str
    plan_tier: str
    membership_role: str
    access_status: str
    platform: PlatformSummaryOut
    permissions: list[str] = Field(default_factory=list)


class PlatformContextOut(BaseModel):
    tenant_id: uuid.UUID
    tenant_name: str
    tenant_slug: str
    tenant_status: str
    plan_tier: str
    membership_role: str
    platform: PlatformSummaryOut
    allowed_module_keys: list[str]
    active_module_keys: list[str]
    allowed_routes: list[str]
    blocked_industry_routes: list[str]
    permissions: list[str]
    subscription_status: str | None = None


class SelectPlatformRequest(BaseModel):
    tenant_id: uuid.UUID
    platform_id: uuid.UUID | None = None
    platform_code: str | None = Field(default=None, max_length=64)


class SelectPlatformResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in_seconds: int
    context: PlatformContextOut


class PlatformModuleMappingOut(BaseModel):
    module_id: uuid.UUID
    module_key: str
    module_name: str
    category: str
    is_enabled: bool
    is_shared: bool
    is_default: bool
    sort_order: int
    tenant_status: str | None = None
    route_path: str | None = None
    min_plan_tier: str = "free"


class PlatformCreateRequest(BaseModel):
    platform_code: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    platform_name: str = Field(min_length=2, max_length=150)
    description: str = Field(default="", max_length=500)
    icon: str = Field(default="Building2", max_length=64)
    industry_id: uuid.UUID | None = None
    dashboard_route: str = Field(default="/dashboard", max_length=120)
    theme_accent: str | None = Field(default=None, max_length=32)
    is_active: bool = True
    sort_order: int = 100
    configuration: dict[str, Any] = Field(default_factory=dict)


class PlatformUpdateRequest(BaseModel):
    platform_name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = Field(default=None, max_length=500)
    icon: str | None = Field(default=None, max_length=64)
    industry_id: uuid.UUID | None = None
    dashboard_route: str | None = Field(default=None, max_length=120)
    theme_accent: str | None = Field(default=None, max_length=32)
    is_active: bool | None = None
    sort_order: int | None = None
    configuration: dict[str, Any] | None = None


class PlatformModuleUpdateItem(BaseModel):
    module_id: uuid.UUID
    is_enabled: bool = True
    is_shared: bool = False
    is_default: bool = True
    sort_order: int = 100


class PlatformModulesBulkUpdateRequest(BaseModel):
    modules: list[PlatformModuleUpdateItem]


class PlatformChangeImpactOut(BaseModel):
    current_platform_code: str
    target_platform_code: str
    preserved_shared_modules: list[str]
    incompatible_active_modules: list[str]
    newly_available_modules: list[str]
    data_preservation_note: str


class PlatformChangeRequestCreate(BaseModel):
    target_platform_id: uuid.UUID
    reason: str = Field(min_length=5, max_length=1000)
    owner_confirmed: bool = False


class PlatformChangeRequestReview(BaseModel):
    decision: str = Field(pattern=r"^(approve|reject)$")
    review_notes: str = Field(default="", max_length=1000)


class PlatformChangeRequestOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    requested_by: uuid.UUID | None
    current_platform_id: uuid.UUID
    target_platform_id: uuid.UUID
    current_platform_code: str | None = None
    target_platform_code: str | None = None
    status: str
    reason: str
    data_impact_summary: dict[str, Any]
    owner_confirmed: bool
    reviewed_by: uuid.UUID | None
    review_notes: str | None
    reviewed_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class PlatformAuditLogOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    tenant_id: uuid.UUID | None
    previous_platform_id: uuid.UUID | None
    selected_platform_id: uuid.UUID | None
    action: str
    outcome: str
    reason: str | None
    ip_address: str | None
    device_info: str | None
    metadata_json: dict[str, Any]
    created_at: datetime
