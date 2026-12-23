"""Phase 12 Business Intelligence, Data Warehouse, Forecasting, Alerts & AI Audit models.

Strict separation from transactional ERP tables: all financial/sales/inventory
authoritative calculations reconcile against Phases 5-11 source tables.
All monetary values use NUMERIC(19,4).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class BiDataset(Base):
    __tablename__ = "bi_datasets"
    __table_args__ = (UniqueConstraint("tenant_id", "dataset_key", name="uq_bi_ds_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    domain: Mapped[str] = mapped_column(String(48), nullable=False)
    required_permission: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="bi:read"
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class BiDatasetField(Base):
    __tablename__ = "bi_dataset_fields"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bi_datasets.id", ondelete="CASCADE"), nullable=False
    )
    field_key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    field_kind: Mapped[str] = mapped_column(String(24), nullable=False)  # dimension | measure
    data_type: Mapped[str] = mapped_column(String(24), nullable=False, server_default="string")


class BiMetric(Base):
    __tablename__ = "bi_metrics"
    __table_args__ = (UniqueConstraint("tenant_id", "metric_key", name="uq_bi_metric_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    metric_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False, server_default="NPR")
    calc_key: Mapped[str] = mapped_column(String(64), nullable=False)


class BiKpiDefinition(Base):
    __tablename__ = "bi_kpi_definitions"
    __table_args__ = (UniqueConstraint("tenant_id", "kpi_code", name="uq_bi_kpi_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kpi_code: Mapped[str] = mapped_column(String(48), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False, server_default="NPR")
    calc_key: Mapped[str] = mapped_column(String(64), nullable=False)  # Allowlisted key, NO SQL
    frequency: Mapped[str] = mapped_column(String(24), nullable=False, server_default="monthly")
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)


class BiKpiTarget(Base):
    __tablename__ = "bi_kpi_targets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kpi_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bi_kpi_definitions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_label: Mapped[str] = mapped_column(String(32), nullable=False)
    target_value: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)


class BiKpiSnapshot(Base):
    """Strictly append-only historical KPI performance snapshots."""

    __tablename__ = "bi_kpi_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kpi_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bi_kpi_definitions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period_label: Mapped[str] = mapped_column(String(32), nullable=False)
    actual_value: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    target_value: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="on_track")
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BiDashboardDefinition(Base):
    __tablename__ = "bi_dashboard_definitions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    scope: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default="personal"
    )  # personal | department | executive | tenant
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BiDashboardWidget(Base):
    __tablename__ = "bi_dashboard_widgets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dashboard_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bi_dashboard_definitions.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    dataset_key: Mapped[str] = mapped_column(String(64), nullable=False)
    chart_type: Mapped[str] = mapped_column(String(32), nullable=False, server_default="kpi")
    position_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    config_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")


class BiDashboardPermission(Base):
    __tablename__ = "bi_dashboard_permissions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dashboard_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bi_dashboard_definitions.id", ondelete="CASCADE"), nullable=False
    )
    role_name: Mapped[str] = mapped_column(String(48), nullable=False)
    can_edit: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class BiReportDefinition(Base):
    __tablename__ = "bi_report_definitions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    dataset_key: Mapped[str] = mapped_column(String(64), nullable=False)
    chart_type: Mapped[str] = mapped_column(String(32), nullable=False, server_default="table")
    dimensions: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    measures: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    filters_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BiReportPermission(Base):
    __tablename__ = "bi_report_permissions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bi_report_definitions.id", ondelete="CASCADE"), nullable=False
    )
    role_name: Mapped[str] = mapped_column(String(48), nullable=False)


class BiDataPipelineDefinition(Base):
    __tablename__ = "bi_data_pipeline_definitions"
    __table_args__ = (UniqueConstraint("tenant_id", "pipeline_key", name="uq_bi_pipe_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pipeline_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    schedule_cron: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class BiDataPipelineRun(Base):
    __tablename__ = "bi_data_pipeline_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    pipeline_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="running")
    rows_processed: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BiDataQualityResult(Base):
    __tablename__ = "bi_data_quality_results"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bi_data_pipeline_runs.id", ondelete="CASCADE"), nullable=False
    )
    check_name: Mapped[str] = mapped_column(String(120), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    details: Mapped[str | None] = mapped_column(String(280), nullable=True)


class BiDataLineageRecord(Base):
    """Strictly append-only source-to-warehouse lineage record."""

    __tablename__ = "bi_data_lineage_records"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_table: Mapped[str] = mapped_column(String(80), nullable=False)
    target_table: Mapped[str] = mapped_column(String(80), nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# Analytical Warehouse Fact Tables (separated from transactional ERP tables)
class BiFactDailyFinancial(Base):
    __tablename__ = "bi_fact_daily_financials"
    __table_args__ = (
        UniqueConstraint("tenant_id", "fact_date", "currency", name="uq_bi_fact_fin_day"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fact_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, server_default="NPR")
    revenue_total: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    expense_total: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    purchase_total: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    net_profit: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    refreshed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BiFactSalesSummary(Base):
    __tablename__ = "bi_fact_sales_summary"
    __table_args__ = (UniqueConstraint("tenant_id", "fact_date", name="uq_bi_fact_sales_day"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    fact_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    order_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    gross_sales: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")


class BiFactInventorySnapshot(Base):
    __tablename__ = "bi_fact_inventory_snapshots"
    __table_args__ = (UniqueConstraint("tenant_id", "snapshot_date", name="uq_bi_fact_inv_day"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    total_valuation: Mapped[Decimal] = mapped_column(
        Numeric(19, 4), nullable=False, server_default="0"
    )
    total_skus: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class BiForecastModel(Base):
    __tablename__ = "bi_forecast_models"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    metric_key: Mapped[str] = mapped_column(String(64), nullable=False)
    algorithm: Mapped[str] = mapped_column(
        String(40), nullable=False, server_default="moving_average"
    )
    horizon_periods: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")


class BiForecastRun(Base):
    __tablename__ = "bi_forecast_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    metric_key: Mapped[str] = mapped_column(String(64), nullable=False)
    mae: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False, server_default="0")
    confidence_label: Mapped[str] = mapped_column(
        String(48), nullable=False, server_default="estimated_statistical_forecast"
    )
    ran_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BiForecastResult(Base):
    __tablename__ = "bi_forecast_results"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bi_forecast_runs.id", ondelete="CASCADE"), nullable=False
    )
    period_index: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_value: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    lower_bound: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    upper_bound: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)


class BiBusinessAlertRule(Base):
    __tablename__ = "bi_business_alert_rules"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    metric_key: Mapped[str] = mapped_column(String(64), nullable=False)
    operator: Mapped[str] = mapped_column(String(8), nullable=False, server_default="gt")
    threshold_value: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, server_default="warning")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class BiBusinessAlertEvent(Base):
    __tablename__ = "bi_business_alert_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bi_business_alert_rules.id", ondelete="CASCADE"), nullable=False
    )
    metric_value: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(String(280), nullable=False)
    is_acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    triggered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BiScheduledReport(Base):
    __tablename__ = "bi_scheduled_reports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("bi_report_definitions.id", ondelete="CASCADE"), nullable=False
    )
    frequency: Mapped[str] = mapped_column(String(24), nullable=False, server_default="weekly")
    recipient_emails: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class BiReportExport(Base):
    __tablename__ = "bi_report_exports"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_name: Mapped[str] = mapped_column(String(160), nullable=False)
    export_format: Mapped[str] = mapped_column(String(16), nullable=False)
    storage_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BiExchangeRateSnapshot(Base):
    __tablename__ = "bi_exchange_rate_snapshots"
    __table_args__ = (CheckConstraint("rate > 0", name="ck_bi_fx_rate_pos"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    to_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(19, 6), nullable=False)
    source: Mapped[str] = mapped_column(String(80), nullable=False, server_default="manual")
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)


class BiAnalyticsAuditLog(Base):
    """Strictly append-only BI, export, and AI insights audit trail."""

    __tablename__ = "bi_analytics_audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    dataset_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
