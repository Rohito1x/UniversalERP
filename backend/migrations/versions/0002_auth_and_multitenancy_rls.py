"""Phase 2 authentication, multi-tenant schema, and PostgreSQL RLS policies.

Revision ID: 0002_auth_and_multitenancy_rls
Revises: 0001_initial_foundation
Create Date: 2026-12-22 17:20:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_auth_and_multitenancy_rls"
down_revision: str | Sequence[str] | None = "0001_initial_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # Fail-closed STABLE helpers reading transaction-local GUCs.
    # Invalid or missing UUID strings safely evaluate to NULL (zero access).
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_tenant_id()
        RETURNS uuid
        LANGUAGE plpgsql
        STABLE
        AS $$
        DECLARE
            raw_val text;
        BEGIN
            raw_val := NULLIF(current_setting('app.current_tenant_id', true), '');
            IF raw_val IS NULL THEN
                RETURN NULL;
            END IF;
            RETURN raw_val::uuid;
        EXCEPTION WHEN invalid_text_representation THEN
            RETURN NULL;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_user_id()
        RETURNS uuid
        LANGUAGE plpgsql
        STABLE
        AS $$
        DECLARE
            raw_val text;
        BEGIN
            raw_val := NULLIF(current_setting('app.current_user_id', true), '');
            IF raw_val IS NULL THEN
                RETURN NULL;
            END IF;
            RETURN raw_val::uuid;
        EXCEPTION WHEN invalid_text_representation THEN
            RETURN NULL;
        END;
        $$;
        """
    )

    # ------------------------------------------------------------------
    # Identity tables
    # ------------------------------------------------------------------
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("normalized_email", sa.String(length=320), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("email_verified", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("phone_verified", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("is_suspended", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("normalized_email", name="uq_users_normalized_email"),
    )
    op.create_index("ix_users_normalized_email", "users", ["normalized_email"], unique=True)
    op.create_index(
        "ix_users_phone_unique_not_null",
        "users",
        ["phone"],
        unique=True,
        postgresql_where=sa.text("phone IS NOT NULL"),
    )

    # ------------------------------------------------------------------
    # Multi-tenant tables
    # ------------------------------------------------------------------
    op.create_table(
        "tenants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_name", sa.String(length=200), nullable=False),
        sa.Column("tenant_slug", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="active", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'suspended', 'deactivated')",
            name="ck_tenants_status_valid",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tenants"),
        sa.UniqueConstraint("tenant_slug", name="uq_tenants_tenant_slug"),
    )
    op.create_index("ix_tenants_tenant_slug", "tenants", ["tenant_slug"], unique=True)
    op.create_index("ix_tenants_status", "tenants", ["status"], unique=False)

    op.create_table(
        "tenant_users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "membership_role", sa.String(length=40), server_default="member", nullable=False
        ),
        sa.Column(
            "membership_status", sa.String(length=32), server_default="invited", nullable=False
        ),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "membership_role IN ('owner', 'admin', 'manager', 'member', 'viewer')",
            name="ck_tenant_users_membership_role_valid",
        ),
        sa.CheckConstraint(
            "membership_status IN ('invited', 'active', 'suspended', 'removed')",
            name="ck_tenant_users_membership_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_tenant_users_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_tenant_users_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_users"),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_tenant_users_tenant_id_user_id"),
    )
    op.create_index("ix_tenant_users_tenant_id", "tenant_users", ["tenant_id"], unique=False)
    op.create_index("ix_tenant_users_user_id", "tenant_users", ["user_id"], unique=False)
    op.create_index(
        "ix_tenant_users_tenant_id_status",
        "tenant_users",
        ["tenant_id", "membership_status"],
        unique=False,
    )
    op.create_index(
        "ix_tenant_users_user_id_status",
        "tenant_users",
        ["user_id", "membership_status"],
        unique=False,
    )

    # ------------------------------------------------------------------
    # Devices, sessions, tokens, verification, reset, history, MFA
    # ------------------------------------------------------------------
    op.create_table(
        "user_devices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("device_name", sa.String(length=200), nullable=False),
        sa.Column("device_type", sa.String(length=32), server_default="unknown", nullable=False),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "trusted_status", sa.String(length=32), server_default="untrusted", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "device_type IN ('web', 'android', 'ios', 'api', 'unknown')",
            name="ck_user_devices_device_type_valid",
        ),
        sa.CheckConstraint(
            "trusted_status IN ('untrusted', 'trusted', 'revoked')",
            name="ck_user_devices_trusted_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_user_devices_user_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_devices"),
    )
    op.create_index("ix_user_devices_user_id", "user_devices", ["user_id"], unique=False)

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=True),
        sa.Column("session_identifier", sa.String(length=128), nullable=False),
        sa.Column("active_tenant_id", sa.Uuid(), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_activity_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_user_sessions_user_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["user_devices.id"],
            name="fk_user_sessions_device_id_user_devices",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["active_tenant_id"],
            ["tenants.id"],
            name="fk_user_sessions_active_tenant_id_tenants",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_sessions"),
        sa.UniqueConstraint("session_identifier", name="uq_user_sessions_session_identifier"),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"], unique=False)
    op.create_index("ix_user_sessions_device_id", "user_sessions", ["device_id"], unique=False)
    op.create_index(
        "ix_user_sessions_session_identifier",
        "user_sessions",
        ["session_identifier"],
        unique=True,
    )
    op.create_index(
        "ix_user_sessions_active_tenant_id", "user_sessions", ["active_tenant_id"], unique=False
    )
    op.create_index(
        "ix_user_sessions_user_id_revoked_at",
        "user_sessions",
        ["user_id", "revoked_at"],
        unique=False,
    )

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("token_family_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_refresh_tokens_user_id_users", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["user_sessions.id"],
            name="fk_refresh_tokens_session_id_user_sessions",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["replaced_by_id"],
            ["refresh_tokens.id"],
            name="fk_refresh_tokens_replaced_by_id_refresh_tokens",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_refresh_tokens"),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"], unique=False)
    op.create_index("ix_refresh_tokens_session_id", "refresh_tokens", ["session_id"], unique=False)
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"], unique=True)
    op.create_index(
        "ix_refresh_tokens_family_id", "refresh_tokens", ["token_family_id"], unique=False
    )
    op.create_index(
        "ix_refresh_tokens_user_session", "refresh_tokens", ["user_id", "session_id"], unique=False
    )

    op.create_table(
        "email_verifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_email_verifications_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_email_verifications"),
        sa.UniqueConstraint("token_hash", name="uq_email_verifications_token_hash"),
    )
    op.create_index(
        "ix_email_verifications_user_id", "email_verifications", ["user_id"], unique=False
    )
    op.create_index(
        "ix_email_verifications_token_hash", "email_verifications", ["token_hash"], unique=True
    )

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_password_reset_tokens_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_password_reset_tokens"),
        sa.UniqueConstraint("token_hash", name="uq_password_reset_tokens_token_hash"),
    )
    op.create_index(
        "ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"], unique=False
    )
    op.create_index(
        "ix_password_reset_tokens_token_hash", "password_reset_tokens", ["token_hash"], unique=True
    )

    op.create_table(
        "login_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column(
            "attempted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ("
            "'success', 'failed_credentials', 'account_suspended', "
            "'account_inactive', 'rate_limited', 'mfa_required', 'email_unverified'"
            ")",
            name="ck_login_history_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_login_history_user_id_users", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_login_history"),
    )
    op.create_index("ix_login_history_user_id", "login_history", ["user_id"], unique=False)
    op.create_index(
        "ix_login_history_user_id_attempted_at",
        "login_history",
        ["user_id", "attempted_at"],
        unique=False,
    )

    op.create_table(
        "user_mfa",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(length=32), server_default="totp", nullable=False),
        sa.Column("encrypted_secret", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("method IN ('totp')", name="ck_user_mfa_method_valid"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_user_mfa_user_id_users", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_mfa"),
        sa.UniqueConstraint("user_id", "method", name="uq_user_mfa_user_id_method"),
    )
    op.create_index("ix_user_mfa_user_id", "user_mfa", ["user_id"], unique=False)

    # ------------------------------------------------------------------
    # Tenant-owned audit table (strictly isolated by RLS)
    # ------------------------------------------------------------------
    op.create_table(
        "tenant_audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("resource_type", sa.String(length=80), nullable=False),
        sa.Column("resource_id", sa.String(length=120), nullable=True),
        sa.Column(
            "event_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_tenant_audit_events_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_tenant_audit_events_actor_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_audit_events"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_tenant_audit_events_tenant_id_id"),
    )
    op.create_index(
        "ix_tenant_audit_events_tenant_id", "tenant_audit_events", ["tenant_id"], unique=False
    )
    op.create_index(
        "ix_tenant_audit_events_actor_user_id",
        "tenant_audit_events",
        ["actor_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_tenant_audit_events_tenant_created",
        "tenant_audit_events",
        ["tenant_id", "created_at"],
        unique=False,
    )

    # ------------------------------------------------------------------
    # Explicit DML grants for erp_app (when role exists)
    # ------------------------------------------------------------------
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
                    users, tenants, tenant_users, user_devices, user_sessions,
                    refresh_tokens, email_verifications, password_reset_tokens,
                    login_history, user_mfa, tenant_audit_events
                TO erp_app;
            END IF;
        END
        $$;
        """
    )

    # ------------------------------------------------------------------
    # PostgreSQL Row-Level Security (ENABLE + FORCE, fail-closed)
    # ------------------------------------------------------------------
    # 1. tenants
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE tenants FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY tenants_select_policy ON tenants
            FOR SELECT
            USING (
                id = app_current_tenant_id()
                OR EXISTS (
                    SELECT 1 FROM tenant_users tu
                    WHERE tu.tenant_id = tenants.id
                      AND tu.user_id = app_current_user_id()
                )
            );
        """
    )
    op.execute(
        """
        CREATE POLICY tenants_insert_policy ON tenants
            FOR INSERT
            WITH CHECK (id = app_current_tenant_id());
        """
    )
    op.execute(
        """
        CREATE POLICY tenants_update_policy ON tenants
            FOR UPDATE
            USING (id = app_current_tenant_id())
            WITH CHECK (id = app_current_tenant_id());
        """
    )
    op.execute(
        """
        CREATE POLICY tenants_delete_policy ON tenants
            FOR DELETE
            USING (id = app_current_tenant_id());
        """
    )

    # 2. tenant_users (no subquery back into tenants -> zero recursion)
    op.execute("ALTER TABLE tenant_users ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE tenant_users FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY tenant_users_select_policy ON tenant_users
            FOR SELECT
            USING (
                tenant_id = app_current_tenant_id()
                OR user_id = app_current_user_id()
            );
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_users_insert_policy ON tenant_users
            FOR INSERT
            WITH CHECK (tenant_id = app_current_tenant_id());
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_users_update_policy ON tenant_users
            FOR UPDATE
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id());
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_users_delete_policy ON tenant_users
            FOR DELETE
            USING (tenant_id = app_current_tenant_id());
        """
    )

    # 3. tenant_audit_events (strict single-tenant isolation)
    op.execute("ALTER TABLE tenant_audit_events ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE tenant_audit_events FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY tenant_audit_events_select_policy ON tenant_audit_events
            FOR SELECT
            USING (tenant_id = app_current_tenant_id());
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_audit_events_insert_policy ON tenant_audit_events
            FOR INSERT
            WITH CHECK (tenant_id = app_current_tenant_id());
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_audit_events_update_policy ON tenant_audit_events
            FOR UPDATE
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id());
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_audit_events_delete_policy ON tenant_audit_events
            FOR DELETE
            USING (tenant_id = app_current_tenant_id());
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_audit_events_select_policy ON tenant_audit_events;")
    op.execute("DROP POLICY IF EXISTS tenant_audit_events_insert_policy ON tenant_audit_events;")
    op.execute("DROP POLICY IF EXISTS tenant_audit_events_update_policy ON tenant_audit_events;")
    op.execute("DROP POLICY IF EXISTS tenant_audit_events_delete_policy ON tenant_audit_events;")
    op.execute("DROP POLICY IF EXISTS tenant_users_select_policy ON tenant_users;")
    op.execute("DROP POLICY IF EXISTS tenant_users_insert_policy ON tenant_users;")
    op.execute("DROP POLICY IF EXISTS tenant_users_update_policy ON tenant_users;")
    op.execute("DROP POLICY IF EXISTS tenant_users_delete_policy ON tenant_users;")
    op.execute("DROP POLICY IF EXISTS tenants_select_policy ON tenants;")
    op.execute("DROP POLICY IF EXISTS tenants_insert_policy ON tenants;")
    op.execute("DROP POLICY IF EXISTS tenants_update_policy ON tenants;")
    op.execute("DROP POLICY IF EXISTS tenants_delete_policy ON tenants;")
    op.drop_table("tenant_audit_events")
    op.drop_table("user_mfa")
    op.drop_table("login_history")
    op.drop_table("password_reset_tokens")
    op.drop_table("email_verifications")
    op.drop_table("refresh_tokens")
    op.drop_table("user_sessions")
    op.drop_table("user_devices")
    op.drop_table("tenant_users")
    op.drop_table("tenants")
    op.drop_table("users")
    op.execute("DROP FUNCTION IF EXISTS app_current_user_id();")
    op.execute("DROP FUNCTION IF EXISTS app_current_tenant_id();")
