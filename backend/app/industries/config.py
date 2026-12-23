"""Tenant-specific industry workflow configuration model & helpers (Phase 7)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, Uuid, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.database.base import Base

DEFAULT_INDUSTRY_CONFIGS: dict[str, dict[str, Any]] = {
    "retail": {
        "enable_pos": True,
        "enable_barcode_scanning": True,
        "enable_wholesale_pricing": True,
        "enable_multi_outlet": True,
        "default_tax_rate": "13.00",
    },
    "restaurant": {
        "enable_dine_in": True,
        "enable_takeaway": True,
        "enable_delivery": True,
        "enable_kitchen_display": True,
        "enable_recipe_costing": True,
        "deduct_ingredients_on": "preparing",
        "service_charge_percent": "0.00",
    },
    "education": {
        "academic_year_label": "2083",
        "grading_system": "gpa_4",
        "attendance_mode": "daily",
        "enable_parent_portal": True,
        "enable_student_portal": True,
    },
    "healthcare": {
        "require_clinical_audit_log": True,
        "restrict_clinical_edits_to_clinicians": True,
        "enable_pharmacy_batch_tracking": True,
        "data_minimization_mode": True,
    },
    "manufacturing": {
        "auto_reserve_materials": True,
        "require_qc_before_finish": True,
        "costing_method": "weighted_average",
    },
    "construction": {
        "enforce_budget_warnings": True,
        "track_site_expenses": True,
    },
    "hotel": {
        "prevent_double_booking": True,
        "default_check_in_time": "14:00",
        "default_check_out_time": "12:00",
        "enable_multi_property": True,
    },
    "transport": {
        "maintenance_alert_days": 14,
        "expiry_alert_days": 30,
        "gps_tracking_enabled": False,
    },
    "agriculture": {
        "season_tracking": True,
        "auto_deduct_inputs": True,
    },
    "consultancy": {
        "enable_timesheets": True,
        "enable_retainers": True,
        "enable_sla_tracking": True,
        "default_billable_currency": "NPR",
    },
}


class IndustryConfig(Base):
    __tablename__ = "industry_configurations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "industry_key", name="uq_industry_cfg_tenant_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    industry_key: Mapped[str] = mapped_column(String(48), nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class IndustryConfigUpdate(BaseModel):
    settings: dict[str, Any] = Field(default_factory=dict)


class IndustryConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    industry_key: str
    settings: dict[str, Any]


def get_industry_config(
    session: Session, *, tenant_id: uuid.UUID, industry_key: str
) -> dict[str, Any]:
    defaults = dict(DEFAULT_INDUSTRY_CONFIGS.get(industry_key, {}))
    row = session.execute(
        select(IndustryConfig).where(
            IndustryConfig.tenant_id == tenant_id,
            IndustryConfig.industry_key == industry_key,
        )
    ).scalar_one_or_none()
    if row is not None and row.settings:
        defaults.update(row.settings)
    return defaults


def upsert_industry_config(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    industry_key: str,
    actor_user_id: uuid.UUID,
    new_settings: dict[str, Any],
) -> dict[str, Any]:
    row = session.execute(
        select(IndustryConfig).where(
            IndustryConfig.tenant_id == tenant_id,
            IndustryConfig.industry_key == industry_key,
        )
    ).scalar_one_or_none()
    merged = dict(DEFAULT_INDUSTRY_CONFIGS.get(industry_key, {}))
    if row is None:
        merged.update(new_settings)
        row = IndustryConfig(
            tenant_id=tenant_id,
            industry_key=industry_key,
            settings=merged,
            updated_by=actor_user_id,
        )
        session.add(row)
    else:
        merged.update(row.settings or {})
        merged.update(new_settings)
        row.settings = merged
        row.updated_by = actor_user_id
    session.flush()
    session.commit()
    return row.settings
