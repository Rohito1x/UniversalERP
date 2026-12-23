"""Multi-tenant workspace and membership SQLAlchemy 2.x models."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

TENANT_STATUSES = ("pending", "active", "suspended", "deactivated")
MEMBERSHIP_ROLES = ("owner", "admin", "manager", "member", "viewer")
MEMBERSHIP_STATUSES = ("invited", "active", "suspended", "removed")


class Tenant(Base):
    """Isolated business workspace entity.

    Protected by PostgreSQL RLS (`ENABLE + FORCE ROW LEVEL SECURITY`).
    """

    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'active', 'suspended', 'deactivated')",
            name="status_valid",
        ),
        CheckConstraint(
            "plan_tier IN ('free', 'starter', 'professional', 'enterprise', 'custom')",
            name="plan_tier_valid",
        ),
        Index("ix_tenants_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_name: Mapped[str] = mapped_column(String(200), nullable=False)
    tenant_slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")
    plan_tier: Mapped[str] = mapped_column(String(32), nullable=False, server_default="free")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class TenantUser(Base):
    """Explicit user membership linking identities to authorized business workspaces.

    Protected by PostgreSQL RLS (`ENABLE + FORCE ROW LEVEL SECURITY`).
    """

    __tablename__ = "tenant_users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_tenant_users_tenant_id_user_id"),
        CheckConstraint(
            "membership_role IN ('owner', 'admin', 'manager', 'member', 'viewer')",
            name="membership_role_valid",
        ),
        CheckConstraint(
            "membership_status IN ('invited', 'active', 'suspended', 'removed')",
            name="membership_status_valid",
        ),
        Index("ix_tenant_users_tenant_id_status", "tenant_id", "membership_status"),
        Index("ix_tenant_users_user_id_status", "user_id", "membership_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    membership_role: Mapped[str] = mapped_column(
        String(40), nullable=False, server_default="member"
    )
    membership_status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="invited"
    )
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
