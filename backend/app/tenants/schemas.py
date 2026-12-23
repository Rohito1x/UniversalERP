"""Pydantic v2 schemas for multi-tenant workspaces and memberships."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr

MembershipRole = Literal["owner", "admin", "manager", "member", "viewer"]
MembershipStatus = Literal["invited", "active", "suspended", "removed"]
TenantStatus = Literal["pending", "active", "suspended", "deactivated"]


class TenantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_name: str
    tenant_slug: str
    status: str
    created_at: datetime
    updated_at: datetime


class TenantWithMembershipResponse(BaseModel):
    id: uuid.UUID
    tenant_name: str
    tenant_slug: str
    status: str
    membership_role: str
    membership_status: str
    joined_at: datetime | None


class SwitchTenantRequest(BaseModel):
    tenant_id: uuid.UUID


class SwitchTenantResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int
    active_tenant: TenantWithMembershipResponse


class InviteMemberRequest(BaseModel):
    email: EmailStr
    membership_role: MembershipRole = "member"


class UpdateMemberRequest(BaseModel):
    membership_role: MembershipRole | None = None
    membership_status: Literal["invited", "active", "suspended"] | None = None


class MemberResponse(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    email: str
    membership_role: str
    membership_status: str
    joined_at: datetime | None
    created_at: datetime
