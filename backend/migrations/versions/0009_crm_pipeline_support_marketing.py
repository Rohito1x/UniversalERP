"""Phase 9 CRM, Sales Pipeline, Customer Support, Marketing & Automation.

Revision ID: 0009_crm_pipeline_support
Revises: 0008_hr_payroll_workforce
Create Date: 2026-12-23 08:10:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import CreateTable

from app.crm import engagement_models as _m

revision: str = "0009_crm_pipeline_support"
down_revision: str | Sequence[str] | None = "0008_hr_payroll_workforce"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORDERED_MODELS = (
    # 9A Foundation & Leads
    _m.CrmSettings,
    _m.CrmLeadSource,
    _m.CrmLead,
    _m.CrmLeadCaptureForm,
    _m.CrmLeadFormSubmission,
    _m.CrmLeadAssignment,
    _m.CrmLeadScoringRule,
    _m.CrmLeadScoreHistory,
    # 9B Pipelines, Opportunities & Customer 360
    _m.CrmPipeline,
    _m.CrmPipelineStage,
    _m.CrmOpportunity,
    _m.CrmOpportunityStageHistory,
    _m.CrmCustomerContact,
    _m.CrmCustomerSegment,
    _m.CrmCustomerTag,
    _m.CrmCustomerTagAssignment,
    # 9C Activities, Tasks, Meetings & Comms
    _m.CrmActivity,
    _m.CrmTask,
    _m.CrmTaskComment,
    _m.CrmMeeting,
    _m.CrmCommunicationTemplate,
    _m.CrmCommunicationLog,
    # 9D Marketing & Email
    _m.CrmMarketingCampaign,
    _m.CrmCampaignContact,
    _m.CrmCampaignAttribution,
    _m.CrmEmailList,
    _m.CrmEmailSubscription,
    _m.CrmEmailSuppression,
    _m.CrmEmailCampaign,
    # 9E Support, SLA, KB & Feedback
    _m.CrmTicketCategory,
    _m.CrmSlaPolicy,
    _m.CrmEscalationRule,
    _m.CrmSupportTicket,
    _m.CrmTicketMessage,
    _m.CrmTicketAttachment,
    _m.CrmSlaEvent,
    _m.CrmKnowledgeCategory,
    _m.CrmKnowledgeArticle,
    _m.CrmKnowledgeArticleFeedback,
    _m.CrmCustomerFeedback,
    # 9F Automation & Audit
    _m.CrmAutomationRule,
    _m.CrmAutomationExecution,
    _m.CrmAuditLog,
)

_APPEND_ONLY_TABLES = frozenset(
    {
        "crm_audit_logs",
        "crm_lead_score_history",
        "crm_opportunity_stage_history",
        "crm_automation_executions",
    }
)

_ROUTE_UPDATES = (("crm", "/crm", "/modules/crm"),)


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

    for mk, new_route, _ in _ROUTE_UPDATES:
        op.execute(
            sa.text("UPDATE module_registry SET route_path = :r WHERE module_key = :k").bindparams(
                r=new_route, k=mk
            )
        )


def downgrade() -> None:
    for mk, _, old_route in _ROUTE_UPDATES:
        op.execute(
            sa.text("UPDATE module_registry SET route_path = :r WHERE module_key = :k").bindparams(
                r=old_route, k=mk
            )
        )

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
