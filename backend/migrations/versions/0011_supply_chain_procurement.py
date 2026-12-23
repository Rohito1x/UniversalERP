"""Phase 11 Supply Chain Management, Procurement, Quality, Logistics & 3-Way Match.

Revision ID: 0011_supply_chain_procurement
Revises: 0010_projects_dms_workflows
Create Date: 2026-12-23 08:42:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.schema import CreateTable

from app.scm import models as _m

revision: str = "0011_supply_chain_procurement"
down_revision: str | Sequence[str] | None = "0010_projects_dms_workflows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORDERED_MODELS = (
    # 11A Supplier Extensions & Portal
    _m.ScmSupplierProfile,
    _m.ScmSupplierContact,
    _m.ScmSupplierDocument,
    _m.ScmSupplierProduct,
    _m.ScmSupplierPerformanceReview,
    _m.ScmSupplierPortalAccount,
    # 11B Procurement & RFQ
    _m.ScmPurchaseRequisition,
    _m.ScmPurchaseRequisitionItem,
    _m.ScmRfq,
    _m.ScmRfqSupplier,
    _m.ScmSupplierQuotation,
    _m.ScmSupplierQuotationItem,
    _m.ScmPoAmendment,
    # 11C Quality Inspection
    _m.ScmQualityInspection,
    _m.ScmQualityInspectionResult,
    # 11D Warehouse Zones, Transfer Events, Replenishment, Forecasting, Batch/Serial, Counts
    _m.ScmWarehouseZone,
    _m.ScmStockTransferEvent,
    _m.ScmReplenishmentRule,
    _m.ScmForecastRecord,
    _m.ScmInventoryBatch,
    _m.ScmInventorySerial,
    _m.ScmCountSession,
    _m.ScmCountItem,
    _m.ScmAdjustmentRecord,
    # 11E Landed Cost & Logistics
    _m.ScmLandedCost,
    _m.ScmLandedCostAllocation,
    _m.ScmShipment,
    _m.ScmShipmentItem,
    _m.ScmShipmentEvent,
    # 11F Three-Way Matching & Audit
    _m.ScmInvoiceMatch,
    _m.ScmAuditLog,
)

_APPEND_ONLY_TABLES = frozenset(
    {
        "scm_audit_logs",
        "scm_stock_transfer_events",
        "scm_shipment_events",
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
