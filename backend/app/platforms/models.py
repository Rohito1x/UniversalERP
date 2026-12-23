"""SQLAlchemy 2.x models for Industry Platform Registry & Strict Access Control.

All tenant-specific tables enforce PostgreSQL ENABLE + FORCE ROW LEVEL SECURITY.
Platform access audit logs are strictly append-only (UPDATE/DELETE denied in RLS).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class IndustryPlatform(Base):
    """Global declarative registry of industry-specific ERP platform experiences."""

    __tablename__ = "industry_platforms"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    platform_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    platform_name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    icon: Mapped[str] = mapped_column(String(64), nullable=False, server_default="Building2")
    industry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("industries.id", ondelete="SET NULL"), nullable=True, index=True
    )
    dashboard_route: Mapped[str] = mapped_column(
        String(120), nullable=False, server_default="/dashboard"
    )
    theme_accent: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="100")
    configuration: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PlatformModule(Base):
    """Maps an industry platform to the exact module_registry entries it permits."""

    __tablename__ = "platform_modules"
    __table_args__ = (
        UniqueConstraint("platform_id", "module_id", name="uq_platform_module"),
        Index("ix_platform_modules_platform_enabled", "platform_id", "is_enabled"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    platform_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("industry_platforms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("module_registry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    is_shared: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="100")
    configuration: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )


class TenantPlatformConfiguration(Base):
    """Tenant-to-platform binding (FORCE RLS). At most one active primary per tenant."""

    __tablename__ = "tenant_platform_configurations"
    __table_args__ = (
        CheckConstraint(
            "activation_status IN ('active', 'suspended', 'pending_migration', 'archived')",
            name="activation_status_valid",
        ),
        Index(
            "ix_tenant_platform_configs_tenant_status",
            "tenant_id",
            "activation_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("industry_platforms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    activation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="active"
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class UserPlatformAccess(Base):
    """Explicit user authorization to enter a tenant's platform (FORCE RLS)."""

    __tablename__ = "user_platform_access"
    __table_args__ = (
        UniqueConstraint("user_id", "tenant_id", "platform_id", name="uq_user_tenant_platform"),
        CheckConstraint(
            "access_status IN ('active', 'suspended', 'revoked')",
            name="access_status_valid",
        ),
        Index("ix_user_platform_access_user_status", "user_id", "access_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("industry_platforms.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    access_status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default="active"
    )
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PlatformAccessAuditLog(Base):
    """Append-only audit log for platform selection, switches, denials, and migrations."""

    __tablename__ = "platform_access_audit_logs"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('allowed', 'denied', 'requested', 'approved', 'rejected')",
            name="outcome_valid",
        ),
        Index("ix_platform_audit_tenant_created", "tenant_id", "created_at"),
        Index("ix_platform_audit_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True, index=True
    )
    previous_platform_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("industry_platforms.id", ondelete="SET NULL"), nullable=True
    )
    selected_platform_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("industry_platforms.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(24), nullable=False, server_default="allowed")
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    device_info: Mapped[str | None] = mapped_column(String(300), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PlatformChangeRequest(Base):
    """Controlled workflow for migrating a tenant's primary platform (FORCE RLS)."""

    __tablename__ = "platform_change_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled', 'completed')",
            name="status_valid",
        ),
        Index("ix_platform_change_requests_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    current_platform_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("industry_platforms.id", ondelete="RESTRICT"), nullable=False
    )
    target_platform_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("industry_platforms.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="pending")
    reason: Mapped[str] = mapped_column(String(1000), nullable=False, server_default="")
    data_impact_summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    owner_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    review_notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
