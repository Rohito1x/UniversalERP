"""Pydantic v2 schemas for the universal module registry, industries, and navigation."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PlanTier = Literal["free", "starter", "professional", "enterprise", "custom"]
DependencyType = Literal["required", "recommended"]


class ModuleDependencyOut(BaseModel):
    module_key: str
    module_name: str
    dependency_type: DependencyType
    min_plan_tier: PlanTier
    is_activated: bool = False


class ModuleCatalogItem(BaseModel):
    id: uuid.UUID
    module_key: str
    module_name: str
    description: str
    category: str
    version: str
    is_core: bool
    is_active: bool
    min_plan_tier: PlanTier
    route_path: str | None
    icon_name: str | None
    nav_group: str | None
    sort_order: int
    required_permission: str | None
    configuration_schema: dict[str, Any]
    dependencies: list[ModuleDependencyOut] = Field(default_factory=list)
    dependents: list[str] = Field(default_factory=list)
    # Tenant-specific status when queried inside a workspace context
    tenant_status: Literal["active", "inactive"] = "inactive"
    activation_source: str | None = None
    is_recommended_for_industry: bool = False
    is_plan_eligible: bool = True
    activated_at: datetime | None = None
    deactivated_at: datetime | None = None


class NavigationItemOut(BaseModel):
    module_key: str
    label: str
    route_path: str
    icon_name: str | None
    nav_group: str
    sort_order: int
    required_permission: str | None


class ActiveModulesResponse(BaseModel):
    tenant_id: uuid.UUID
    plan_tier: str
    membership_role: str
    permissions: list[str]
    industries: list[dict[str, Any]]
    modules: list[ModuleCatalogItem]
    navigation: list[NavigationItemOut]
    version: int


class ModuleConfigurationResponse(BaseModel):
    tenant_id: uuid.UUID
    module_key: str
    status: str
    configuration: dict[str, Any]
    configuration_schema: dict[str, Any]


class UpdateModuleConfigurationRequest(BaseModel):
    configuration: dict[str, Any] = Field(default_factory=dict)


class ModuleActionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=250)


class ModuleActionResponse(BaseModel):
    module: ModuleCatalogItem
    auto_activated_dependencies: list[str] = Field(default_factory=list)
    affected_dependents: list[str] = Field(default_factory=list)
    message: str


class ModuleActivationHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    module_id: uuid.UUID
    previous_status: str | None
    new_status: str
    performed_by: uuid.UUID | None
    reason: str | None
    created_at: datetime


class IndustryRegistryOut(BaseModel):
    id: uuid.UUID
    industry_key: str
    industry_name: str
    description: str | None
    is_active: bool
    default_module_keys: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class IndustryWithModulesOut(IndustryRegistryOut):
    modules: list[ModuleCatalogItem] = Field(default_factory=list)


# Super Admin request/response schemas
class AdminModuleDependencyIn(BaseModel):
    dependency_module_key: str = Field(..., min_length=2, max_length=64)
    dependency_type: DependencyType = "required"


class AdminCreateModuleRequest(BaseModel):
    module_key: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z][a-z0-9_]{1,63}$")
    module_name: str = Field(..., min_length=2, max_length=150)
    description: str = Field(default="", max_length=500)
    category: str = Field(..., min_length=2, max_length=40)
    version: str = Field(default="1.0.0", max_length=32)
    is_core: bool = False
    is_active: bool = True
    min_plan_tier: PlanTier = "free"
    route_path: str | None = Field(default=None, max_length=120)
    icon_name: str | None = Field(default=None, max_length=64)
    nav_group: str | None = Field(default=None, max_length=64)
    sort_order: int = Field(default=100, ge=0, le=9999)
    required_permission: str | None = Field(default=None, max_length=80)
    configuration_schema: dict[str, Any] = Field(default_factory=dict)
    dependencies: list[AdminModuleDependencyIn] = Field(default_factory=list)


class AdminUpdateModuleRequest(BaseModel):
    module_name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = Field(default=None, max_length=500)
    category: str | None = Field(default=None, min_length=2, max_length=40)
    version: str | None = Field(default=None, max_length=32)
    is_core: bool | None = None
    is_active: bool | None = None
    min_plan_tier: PlanTier | None = None
    route_path: str | None = Field(default=None, max_length=120)
    icon_name: str | None = Field(default=None, max_length=64)
    nav_group: str | None = Field(default=None, max_length=64)
    sort_order: int | None = Field(default=None, ge=0, le=9999)
    required_permission: str | None = Field(default=None, max_length=80)
    configuration_schema: dict[str, Any] | None = None
    dependencies: list[AdminModuleDependencyIn] | None = None


class AdminModuleDetailOut(ModuleCatalogItem):
    active_tenant_count: int = 0


class AdminCreateIndustryRequest(BaseModel):
    industry_key: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z][a-z0-9_]{1,63}$")
    industry_name: str = Field(..., min_length=2, max_length=150)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool = True
    default_module_keys: list[str] = Field(default_factory=list)


class AdminUpdateIndustryRequest(BaseModel):
    industry_name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None
    default_module_keys: list[str] | None = None
