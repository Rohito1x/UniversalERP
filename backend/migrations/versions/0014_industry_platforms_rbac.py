"""Alembic migration 0014: Industry Platforms Registry & Strict Access Control.

Creates:
- industry_platforms (global catalog; read-all, write-platform-admin; FORCE RLS)
- platform_modules (platform->module mapping; read-all, write-platform-admin; FORCE RLS)
- tenant_platform_configurations (FORCE RLS; partial unique active primary per tenant)
- user_platform_access (FORCE RLS; explicit user authorization per tenant+platform)
- platform_access_audit_logs (FORCE RLS; strictly append-only)
- platform_change_requests (FORCE RLS; controlled platform migration workflow)
- user_sessions.active_platform_id (nullable FK to industry_platforms.id)

Seeds all 20 required industry platforms from app.platforms.catalog, maps exact
module_registry entries, and backfills existing tenants & memberships safely without
deleting any existing records.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.platforms.catalog import INDUSTRY_SLUG_TO_PLATFORM_CODE, PLATFORM_CATALOG

revision: str = "0014_industry_platforms_rbac"
down_revision: str | None = "0013_saas_admin_subscriptions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NS = uuid.UUID("a3f0c8d1-5b42-4e79-9c21-8f4d2e6b1a90")


def _det_uuid(label: str) -> uuid.UUID:
    return uuid.uuid5(_NS, label)


def upgrade() -> None:
    op.create_table(
        "industry_platforms",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("platform_code", sa.String(64), nullable=False, unique=True),
        sa.Column("platform_name", sa.String(150), nullable=False),
        sa.Column("description", sa.String(500), nullable=False, server_default=""),
        sa.Column("icon", sa.String(64), nullable=False, server_default="Building2"),
        sa.Column(
            "industry_id",
            sa.Uuid(),
            sa.ForeignKey("industries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("dashboard_route", sa.String(120), nullable=False, server_default="/dashboard"),
        sa.Column("theme_accent", sa.String(32), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
        sa.Column(
            "configuration",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_industry_platforms_platform_code", "industry_platforms", ["platform_code"])
    op.create_index("ix_industry_platforms_industry_id", "industry_platforms", ["industry_id"])

    op.create_table(
        "platform_modules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "platform_id",
            sa.Uuid(),
            sa.ForeignKey("industry_platforms.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "module_id",
            sa.Uuid(),
            sa.ForeignKey("module_registry.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_shared", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
        sa.Column(
            "configuration",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.UniqueConstraint("platform_id", "module_id", name="uq_platform_module"),
    )
    op.create_index("ix_platform_modules_platform_id", "platform_modules", ["platform_id"])
    op.create_index("ix_platform_modules_module_id", "platform_modules", ["module_id"])
    op.create_index(
        "ix_platform_modules_platform_enabled", "platform_modules", ["platform_id", "is_enabled"]
    )

    op.create_table(
        "tenant_platform_configurations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "platform_id",
            sa.Uuid(),
            sa.ForeignKey("industry_platforms.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("activation_status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "activated_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "activation_status IN ('active', 'suspended', 'pending_migration', 'archived')",
            name="ck_tpc_activation_status_valid",
        ),
    )
    op.create_index(
        "ix_tenant_platform_configurations_tenant_id",
        "tenant_platform_configurations",
        ["tenant_id"],
    )
    op.create_index(
        "ix_tenant_platform_configurations_platform_id",
        "tenant_platform_configurations",
        ["platform_id"],
    )
    op.create_index(
        "ix_tenant_platform_configs_tenant_status",
        "tenant_platform_configurations",
        ["tenant_id", "activation_status"],
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_tenant_primary_active_platform
        ON tenant_platform_configurations (tenant_id)
        WHERE is_primary = true AND activation_status = 'active';
        """
    )

    op.create_table(
        "user_platform_access",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "platform_id",
            sa.Uuid(),
            sa.ForeignKey("industry_platforms.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("access_status", sa.String(24), nullable=False, server_default="active"),
        sa.Column(
            "assigned_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("user_id", "tenant_id", "platform_id", name="uq_user_tenant_platform"),
        sa.CheckConstraint(
            "access_status IN ('active', 'suspended', 'revoked')",
            name="ck_upa_access_status_valid",
        ),
    )
    op.create_index("ix_user_platform_access_user_id", "user_platform_access", ["user_id"])
    op.create_index("ix_user_platform_access_tenant_id", "user_platform_access", ["tenant_id"])
    op.create_index("ix_user_platform_access_platform_id", "user_platform_access", ["platform_id"])
    op.create_index(
        "ix_user_platform_access_user_status", "user_platform_access", ["user_id", "access_status"]
    )

    op.create_table(
        "platform_access_audit_logs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "previous_platform_id",
            sa.Uuid(),
            sa.ForeignKey("industry_platforms.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "selected_platform_id",
            sa.Uuid(),
            sa.ForeignKey("industry_platforms.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(24), nullable=False, server_default="allowed"),
        sa.Column("reason", sa.String(500), nullable=True),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("device_info", sa.String(300), nullable=True),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "outcome IN ('allowed', 'denied', 'requested', 'approved', 'rejected')",
            name="ck_paal_outcome_valid",
        ),
    )
    op.create_index("ix_platform_access_audit_logs_user_id", "platform_access_audit_logs", ["user_id"])
    op.create_index(
        "ix_platform_access_audit_logs_tenant_id", "platform_access_audit_logs", ["tenant_id"]
    )
    op.create_index("ix_platform_access_audit_logs_action", "platform_access_audit_logs", ["action"])
    op.create_index(
        "ix_platform_audit_tenant_created",
        "platform_access_audit_logs",
        ["tenant_id", "created_at"],
    )
    op.create_index(
        "ix_platform_audit_user_created",
        "platform_access_audit_logs",
        ["user_id", "created_at"],
    )

    op.create_table(
        "platform_change_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "requested_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "current_platform_id",
            sa.Uuid(),
            sa.ForeignKey("industry_platforms.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "target_platform_id",
            sa.Uuid(),
            sa.ForeignKey("industry_platforms.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("reason", sa.String(1000), nullable=False, server_default=""),
        sa.Column(
            "data_impact_summary",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("owner_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "reviewed_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("review_notes", sa.String(1000), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled', 'completed')",
            name="ck_pcr_status_valid",
        ),
    )
    op.create_index("ix_platform_change_requests_tenant_id", "platform_change_requests", ["tenant_id"])
    op.create_index(
        "ix_platform_change_requests_tenant_status",
        "platform_change_requests",
        ["tenant_id", "status"],
    )

    op.add_column(
        "user_sessions",
        sa.Column(
            "active_platform_id",
            sa.Uuid(),
            sa.ForeignKey("industry_platforms.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_user_sessions_active_platform_id", "user_sessions", ["active_platform_id"]
    )

    # Seed the 20 industry platforms and exact module mappings BEFORE enabling FORCE RLS
    # so erp_migrator inserts cleanly without needing admin GUCs.
    conn = op.get_bind()
    industry_map = {
        row[0]: row[1]
        for row in conn.execute(sa.text("SELECT slug, id FROM industries")).fetchall()
    }
    module_map = {
        row[0]: row[1]
        for row in conn.execute(sa.text("SELECT module_key, id FROM module_registry")).fetchall()
    }

    platform_id_by_code: dict[str, uuid.UUID] = {}
    for seed in PLATFORM_CATALOG:
        pid = _det_uuid(f"platform:{seed.platform_code}")
        platform_id_by_code[seed.platform_code] = pid
        conn.execute(
            sa.text(
                """
                INSERT INTO industry_platforms
                  (id, platform_code, platform_name, description, icon, industry_id,
                   dashboard_route, theme_accent, is_active, sort_order, configuration)
                VALUES
                  (:id, :code, :name, :desc, :icon, :ind_id,
                   :route, :accent, true, :sort_order, CAST(:cfg AS jsonb))
                ON CONFLICT (platform_code) DO NOTHING
                """
            ),
            {
                "id": pid,
                "code": seed.platform_code,
                "name": seed.platform_name,
                "desc": seed.description,
                "icon": seed.icon,
                "ind_id": industry_map.get(seed.industry_slug) if seed.industry_slug else None,
                "route": seed.dashboard_route,
                "accent": seed.theme_accent,
                "sort_order": seed.sort_order,
                "cfg": json.dumps(seed.configuration),
            },
        )
        shared_set = set(seed.shared_modules)
        for idx, mod_key in enumerate(seed.all_module_keys):
            mid = module_map.get(mod_key)
            if mid is None:
                continue
            conn.execute(
                sa.text(
                    """
                    INSERT INTO platform_modules
                      (id, platform_id, module_id, is_enabled, is_shared, is_default,
                       sort_order, configuration)
                    VALUES
                      (:id, :pid, :mid, true, :is_shared, true, :sort_order, '{}'::jsonb)
                    ON CONFLICT (platform_id, module_id) DO NOTHING
                    """
                ),
                {
                    "id": _det_uuid(f"pmod:{seed.platform_code}:{mod_key}"),
                    "pid": pid,
                    "mid": mid,
                    "is_shared": mod_key in shared_set,
                    "sort_order": (idx + 1) * 10,
                },
            )

    # Backfill existing tenants -> primary platform from their primary tenant_industries row
    existing_tenants = conn.execute(
        sa.text(
            """
            SELECT t.id, i.slug
            FROM tenants t
            LEFT JOIN tenant_industries ti ON ti.tenant_id = t.id AND ti.is_primary = true
            LEFT JOIN industries i ON i.id = ti.industry_id
            """
        )
    ).fetchall()
    fallback_pid = platform_id_by_code["general_business_erp"]
    for tenant_id, ind_slug in existing_tenants:
        pcode = INDUSTRY_SLUG_TO_PLATFORM_CODE.get(ind_slug or "", "general_business_erp")
        pid = platform_id_by_code.get(pcode, fallback_pid)
        conn.execute(
            sa.text(
                """
                INSERT INTO tenant_platform_configurations
                  (id, tenant_id, platform_id, is_primary, activation_status, activated_at)
                VALUES
                  (:id, :tid, :pid, true, 'active', now())
                ON CONFLICT DO NOTHING
                """
            ),
            {"id": _det_uuid(f"tpc:{tenant_id}:{pid}"), "tid": tenant_id, "pid": pid},
        )
        # Backfill active tenant memberships into user_platform_access
        members = conn.execute(
            sa.text(
                "SELECT user_id FROM tenant_users WHERE tenant_id = :tid AND membership_status = 'active'"
            ),
            {"tid": tenant_id},
        ).fetchall()
        for (uid,) in members:
            conn.execute(
                sa.text(
                    """
                    INSERT INTO user_platform_access
                      (id, user_id, tenant_id, platform_id, access_status)
                    VALUES
                      (:id, :uid, :tid, :pid, 'active')
                    ON CONFLICT (user_id, tenant_id, platform_id) DO NOTHING
                    """
                ),
                {
                    "id": _det_uuid(f"upa:{uid}:{tenant_id}:{pid}"),
                    "uid": uid,
                    "tid": tenant_id,
                    "pid": pid,
                },
            )

    # ENABLE + FORCE ROW LEVEL SECURITY on all 6 tables
    for tbl in (
        "industry_platforms",
        "platform_modules",
        "tenant_platform_configurations",
        "user_platform_access",
        "platform_access_audit_logs",
        "platform_change_requests",
    ):
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;")

    # Global catalogs: read-all, write-platform-admin only
    for tbl in ("industry_platforms", "platform_modules"):
        op.execute(f'CREATE POLICY "{tbl}_read_all" ON {tbl} FOR SELECT USING (true);')
        op.execute(
            f'CREATE POLICY "{tbl}_admin_insert" ON {tbl} FOR INSERT '
            "WITH CHECK (app_is_platform_admin());"
        )
        op.execute(
            f'CREATE POLICY "{tbl}_admin_update" ON {tbl} FOR UPDATE '
            "USING (app_is_platform_admin()) WITH CHECK (app_is_platform_admin());"
        )
        op.execute(
            f'CREATE POLICY "{tbl}_admin_delete" ON {tbl} FOR DELETE '
            "USING (app_is_platform_admin());"
        )

    # Tenant-scoped tables: tenant OR platform admin
    for tbl in ("tenant_platform_configurations", "platform_change_requests"):
        op.execute(
            f'CREATE POLICY "{tbl}_select" ON {tbl} FOR SELECT '
            "USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )
        op.execute(
            f'CREATE POLICY "{tbl}_insert" ON {tbl} FOR INSERT '
            "WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )
        op.execute(
            f'CREATE POLICY "{tbl}_update" ON {tbl} FOR UPDATE '
            "USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin()) "
            "WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )
        op.execute(
            f'CREATE POLICY "{tbl}_delete" ON {tbl} FOR DELETE '
            "USING (app_is_platform_admin());"
        )

    # user_platform_access: own user (for login discovery) OR active tenant OR platform admin
    op.execute(
        'CREATE POLICY "user_platform_access_select" ON user_platform_access FOR SELECT '
        "USING (user_id = app_current_user_id() OR tenant_id = app_current_tenant_id() "
        "OR app_is_platform_admin());"
    )
    op.execute(
        'CREATE POLICY "user_platform_access_insert" ON user_platform_access FOR INSERT '
        "WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
    )
    op.execute(
        'CREATE POLICY "user_platform_access_update" ON user_platform_access FOR UPDATE '
        "USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin()) "
        "WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
    )
    op.execute(
        'CREATE POLICY "user_platform_access_delete" ON user_platform_access FOR DELETE '
        "USING (app_is_platform_admin());"
    )

    # platform_access_audit_logs: STRICTLY APPEND-ONLY (no UPDATE or DELETE allowed)
    op.execute(
        'CREATE POLICY "platform_access_audit_logs_select" ON platform_access_audit_logs '
        "FOR SELECT USING (tenant_id = app_current_tenant_id() OR user_id = app_current_user_id() "
        "OR app_is_platform_admin());"
    )
    op.execute(
        'CREATE POLICY "platform_access_audit_logs_insert" ON platform_access_audit_logs '
        "FOR INSERT WITH CHECK (tenant_id = app_current_tenant_id() "
        "OR user_id = app_current_user_id() OR app_is_platform_admin());"
    )
    op.execute(
        'CREATE POLICY "platform_access_audit_logs_no_update" ON platform_access_audit_logs '
        "FOR UPDATE USING (false);"
    )
    op.execute(
        'CREATE POLICY "platform_access_audit_logs_no_delete" ON platform_access_audit_logs '
        "FOR DELETE USING (false);"
    )

    # Grant DML to least-privilege erp_app role
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON
              industry_platforms,
              platform_modules,
              tenant_platform_configurations,
              user_platform_access,
              platform_change_requests
            TO erp_app;
            GRANT SELECT, INSERT ON platform_access_audit_logs TO erp_app;
          END IF;
        END$$;
        """
    )


def downgrade() -> None:
    op.drop_index("ix_user_sessions_active_platform_id", table_name="user_sessions")
    op.drop_column("user_sessions", "active_platform_id")
    op.drop_table("platform_change_requests")
    op.drop_table("platform_access_audit_logs")
    op.drop_table("user_platform_access")
    op.drop_index("uq_tenant_primary_active_platform", table_name="tenant_platform_configurations")
    op.drop_table("tenant_platform_configurations")
    op.drop_table("platform_modules")
    op.drop_table("industry_platforms")
