"""Phase 4 universal module registry, industry defaults, dependency DAG, and tenant activations."""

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

PLAN_RANK: dict[str, int] = {
    "free": 0,
    "starter": 1,
    "professional": 2,
    "enterprise": 3,
    "custom": 4,
}


class ModuleRegistry(Base):
    """Global declarative ERP module catalog (never stores executable code)."""

    __tablename__ = "module_registry"
    __table_args__ = (
        CheckConstraint(
            "min_plan_tier IN ('free', 'starter', 'professional', 'enterprise', 'custom')",
            name="min_plan_tier_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    module_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    module_name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False, server_default="1.0.0")
    is_core: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    min_plan_tier: Mapped[str] = mapped_column(String(32), nullable=False, server_default="free")
    route_path: Mapped[str | None] = mapped_column(String(120), nullable=True)
    icon_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    nav_group: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="100")
    required_permission: Mapped[str | None] = mapped_column(String(80), nullable=True)
    configuration_schema: Mapped[dict[str, Any]] = mapped_column(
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


class IndustryModuleDefault(Base):
    """Maps industries (reusing ``industries`` table from Phase 3) to default modules."""

    __tablename__ = "industry_module_defaults"
    __table_args__ = (
        UniqueConstraint("industry_id", "module_id", name="uq_industry_module_default"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    industry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("industries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("module_registry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ModuleDependency(Base):
    """Directed acyclic dependency edges between ERP modules."""

    __tablename__ = "module_dependencies"
    __table_args__ = (
        UniqueConstraint("module_id", "dependency_module_id", name="uq_module_dependency_pair"),
        CheckConstraint("module_id <> dependency_module_id", name="no_self_dependency"),
        CheckConstraint(
            "dependency_type IN ('required', 'recommended')",
            name="dependency_type_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    module_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("module_registry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dependency_module_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("module_registry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dependency_type: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="required"
    )


class TenantIndustry(Base):
    """Links tenants to one or more industries (FORCE RLS)."""

    __tablename__ = "tenant_industries"
    __table_args__ = (UniqueConstraint("tenant_id", "industry_id", name="uq_tenant_industry"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    industry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("industries.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TenantModule(Base):
    """Per-tenant activation state & safe configuration for ERP modules (FORCE RLS)."""

    __tablename__ = "tenant_modules"
    __table_args__ = (
        UniqueConstraint("tenant_id", "module_id", name="uq_tenant_module"),
        CheckConstraint("status IN ('active', 'inactive')", name="status_valid"),
        CheckConstraint(
            "activation_source IN ('auto_industry', 'auto_dependency', 'manual', 'core_default')",
            name="activation_source_valid",
        ),
        Index("ix_tenant_modules_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("module_registry.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="active")
    activation_source: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="manual"
    )
    activated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    configuration: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )


class ModuleActivationHistory(Base):
    """Append-only history of module activations and deactivations per tenant (FORCE RLS)."""

    __tablename__ = "module_activation_history"
    __table_args__ = (Index("ix_mod_act_hist_tenant_created", "tenant_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("module_registry.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    new_status: Mapped[str] = mapped_column(String(24), nullable=False)
    performed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
