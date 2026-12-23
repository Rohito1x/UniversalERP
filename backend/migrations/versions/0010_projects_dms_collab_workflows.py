"""Phase 10 Project Management, DMS, Collaboration & Workflow Engine.

Revision ID: 0010_projects_dms_workflows
Revises: 0009_crm_pipeline_support
Create Date: 2026-12-23 08:35:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.schema import CreateTable

from app.dms import models as _dms_m
from app.projects import models as _pm_m
from app.workflows import models as _wf_m

revision: str = "0010_projects_dms_workflows"
down_revision: str | Sequence[str] | None = "0009_crm_pipeline_support"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORDERED_MODELS = (
    # Projects, Tasks, Planning, Time & Budgets
    _pm_m.PmProjectStatus,
    _pm_m.PmProjectRole,
    _pm_m.PmProject,
    _pm_m.PmProjectMember,
    _pm_m.PmProjectMilestone,
    _pm_m.PmProjectTask,
    _pm_m.PmTaskChecklist,
    _pm_m.PmTaskDependency,
    _pm_m.PmTaskComment,
    _pm_m.PmTaskAttachment,
    _pm_m.PmTimeEntry,
    _pm_m.PmTimesheet,
    _pm_m.PmTimesheetApproval,
    _pm_m.PmResourceAllocation,
    _pm_m.PmBudgetCategory,
    _pm_m.PmProjectBudget,
    _pm_m.PmProjectCostRecord,
    _pm_m.PmRecurringTaskRule,
    _pm_m.PmActivityLog,
    _pm_m.PmAuditLog,
    # DMS, Signatures & Collaboration
    _dms_m.DmsFolder,
    _dms_m.DmsDocument,
    _dms_m.DmsDocumentVersion,
    _dms_m.DmsDocumentPermission,
    _dms_m.DmsDocumentAccessLog,
    _dms_m.DmsDocumentApproval,
    _dms_m.DmsSignatureRequest,
    _dms_m.DmsSignatureEvent,
    _dms_m.CollabConversation,
    _dms_m.CollabMessage,
    _dms_m.CollabMessageAttachment,
    # Workflow Engine
    _wf_m.WfDefinition,
    _wf_m.WfVersion,
    _wf_m.WfStage,
    _wf_m.WfExecution,
    _wf_m.WfApprovalRecord,
)

_APPEND_ONLY_TABLES = frozenset(
    {
        "pm_activity_logs",
        "pm_audit_logs",
        "dms_document_access_logs",
        "dms_signature_events",
        "wf_approval_records",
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
