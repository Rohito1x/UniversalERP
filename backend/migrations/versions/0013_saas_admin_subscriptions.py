"""Phase 13 SaaS Platform Administration, Subscription Billing & White-Labeling.

Revision ID: 0013_saas_admin_subscriptions
Revises: 0012_bi_warehouse_analytics_ai
Create Date: 2026-12-23 09:05:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from sqlalchemy.schema import CreateTable

from app.admin import models as _adm_m
from app.subscriptions import models as _sub_m

revision: str = "0013_saas_admin_subscriptions"
down_revision: str | Sequence[str] | None = "0012_bi_warehouse_analytics_ai"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_SCOPED_MODELS = (
    _sub_m.SubscriptionEntitlement,
    _sub_m.TenantSubscription,
    _sub_m.SubscriptionHistory,
    _sub_m.SubscriptionAddon,
    _sub_m.SubscriptionInvoice,
    _sub_m.SubscriptionInvoiceItem,
    _sub_m.SubscriptionPayment,
    _sub_m.PaymentProviderTransaction,
    _sub_m.SubscriptionRefund,
    _sub_m.SubscriptionCreditNote,
    _sub_m.TrialRecord,
    _sub_m.TenantUsageRecord,
    _sub_m.TenantUsageAggregate,
    _sub_m.TenantLifecycleEvent,
    _sub_m.TenantRetentionPolicy,
    _sub_m.TenantDeletionRequest,
    _sub_m.TenantCustomDomain,
    _sub_m.TenantBrandingSettings,
)

_PLAN_READ_GLOBAL_MODELS = (
    _sub_m.SubscriptionPlan,
    _sub_m.SubscriptionPlanFeature,
)

_PLATFORM_ONLY_MODELS = (
    _sub_m.PaymentWebhookEvent,
    _adm_m.PlatformSettings,
    _adm_m.PlatformAdminAccount,
    _adm_m.PlatformAdminSession,
    _adm_m.PlatformAdminAuditLog,
    _adm_m.PlatformSupportTicket,
    _adm_m.PlatformAnnouncement,
    _adm_m.PlatformFeatureFlag,
    _adm_m.PlatformApiKey,
    _adm_m.PlatformWebhook,
    _adm_m.PlatformWebhookDelivery,
)

_APPEND_ONLY_TABLES = frozenset(
    {
        "subscription_history",
        "tenant_lifecycle_events",
        "platform_admin_audit_logs",
    }
)


def upgrade() -> None:
    all_models = _PLAN_READ_GLOBAL_MODELS + _TENANT_SCOPED_MODELS + _PLATFORM_ONLY_MODELS
    all_names: list[str] = []
    for model in all_models:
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

    # Plan catalog: readable by all authenticated users; modifiable only by platform admin
    for model in _PLAN_READ_GLOBAL_MODELS:
        name = model.__table__.name
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY;")
        op.execute(f"CREATE POLICY {name}_select_policy ON {name} FOR SELECT USING (true);")
        op.execute(
            f"CREATE POLICY {name}_insert_policy ON {name} FOR INSERT "
            "WITH CHECK (app_is_platform_admin());"
        )
        op.execute(
            f"CREATE POLICY {name}_update_policy ON {name} FOR UPDATE "
            "USING (app_is_platform_admin()) WITH CHECK (app_is_platform_admin());"
        )
        op.execute(
            f"CREATE POLICY {name}_delete_policy ON {name} FOR DELETE "
            "USING (app_is_platform_admin());"
        )

    # Tenant-scoped subscription & lifecycle tables (tenant reads own OR platform admin)
    for model in _TENANT_SCOPED_MODELS:
        name = model.__table__.name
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

    # Strictly platform-admin-only tables (ordinary tenant users see 0 rows!)
    for model in _PLATFORM_ONLY_MODELS:
        name = model.__table__.name
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"CREATE POLICY {name}_select_policy ON {name} FOR SELECT "
            "USING (app_is_platform_admin());"
        )
        op.execute(
            f"CREATE POLICY {name}_insert_policy ON {name} FOR INSERT "
            "WITH CHECK (app_is_platform_admin());"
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
                "USING (app_is_platform_admin()) WITH CHECK (app_is_platform_admin());"
            )
            op.execute(
                f"CREATE POLICY {name}_delete_policy ON {name} FOR DELETE "
                "USING (app_is_platform_admin());"
            )


def downgrade() -> None:
    all_models = _PLAN_READ_GLOBAL_MODELS + _TENANT_SCOPED_MODELS + _PLATFORM_ONLY_MODELS
    for model in reversed(all_models):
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
