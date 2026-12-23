"""Phase 12 Business Intelligence, Data Warehouse, Forecasting, Alerts & AI Insights.

Revision ID: 0012_bi_warehouse_analytics_ai
Revises: 0011_supply_chain_procurement
Create Date: 2026-12-23 08:48:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.schema import CreateTable

from app.bi import models as _m

revision: str = "0012_bi_warehouse_analytics_ai"
down_revision: str | Sequence[str] | None = "0011_supply_chain_procurement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORDERED_MODELS = (
    _m.BiDataset,
    _m.BiDatasetField,
    _m.BiMetric,
    _m.BiKpiDefinition,
    _m.BiKpiTarget,
    _m.BiKpiSnapshot,
    _m.BiDashboardDefinition,
    _m.BiDashboardWidget,
    _m.BiDashboardPermission,
    _m.BiReportDefinition,
    _m.BiReportPermission,
    _m.BiDataPipelineDefinition,
    _m.BiDataPipelineRun,
    _m.BiDataQualityResult,
    _m.BiDataLineageRecord,
    _m.BiFactDailyFinancial,
    _m.BiFactSalesSummary,
    _m.BiFactInventorySnapshot,
    _m.BiForecastModel,
    _m.BiForecastRun,
    _m.BiForecastResult,
    _m.BiBusinessAlertRule,
    _m.BiBusinessAlertEvent,
    _m.BiScheduledReport,
    _m.BiReportExport,
    _m.BiExchangeRateSnapshot,
    _m.BiAnalyticsAuditLog,
)

_APPEND_ONLY_TABLES = frozenset(
    {
        "bi_kpi_snapshots",
        "bi_data_lineage_records",
        "bi_analytics_audit_logs",
    }
)


def upgrade() -> None:
    all_names: list[str] = []
    for model in _ORDERED_MODELS:
        tbl = model.__table__
        all_names.append(tbl.name)
        op.execute(CreateTable(tbl))
        for col in tbl.columns:
            if col.index and col.name != "id":
                op.create_index(f"ix_{tbl.name}_{col.name}", tbl.name, [col.name])

    table_csv = ", ".join(all_names)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table_csv} TO erp_app;
            END IF;
        END
        $$;
        """
    )

    for name in all_names:
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"CREATE POLICY {name}_select_policy ON {name} FOR SELECT "
            "USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )
        op.execute(
            f"CREATE POLICY {name}_insert_policy ON {name} FOR INSERT "
            "WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )
        if name in _APPEND_ONLY_TABLES:
            op.execute(
                f"CREATE POLICY {name}_no_update_policy ON {name} FOR UPDATE "
                "USING (false) WITH CHECK (false);"
            )
            op.execute(
                f"CREATE POLICY {name}_no_delete_policy ON {name} FOR DELETE USING (false);"
            )
        else:
            op.execute(
                f"CREATE POLICY {name}_update_policy ON {name} FOR UPDATE "
                "USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin()) "
                "WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
            )
            op.execute(
                f"CREATE POLICY {name}_delete_policy ON {name} FOR DELETE "
                "USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
            )


def downgrade() -> None:
    for model in reversed(_ORDERED_MODELS):
        name = model.__table__.name
        for suffix in (
            "select_policy",
            "insert_policy",
            "update_policy",
            "delete_policy",
            "no_update_policy",
            "no_delete_policy",
        ):
            op.execute(f"DROP POLICY IF EXISTS {name}_{suffix} ON {name};")
        op.drop_table(name)
