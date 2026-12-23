"""Alembic migration 0015: Brevo Email OTP Authentication table."""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015_brevo_email_otp_auth"
down_revision: str | None = "0014_industry_platforms_rbac"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "email_otp_codes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("purpose", sa.String(32), nullable=False, server_default="login"),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("salt", sa.String(32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("provider", sa.String(32), nullable=False, server_default="brevo"),
        sa.Column("provider_message_id", sa.String(128), nullable=True),
        sa.Column("ip_address", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.String(512), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "purpose IN ('login', 'verify_email', 'password_reset', 'step_up')",
            name="ck_email_otp_purpose_valid",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_email_otp_attempts_nonneg"),
    )
    op.create_index("ix_email_otp_codes_user_id", "email_otp_codes", ["user_id"])
    op.create_index("ix_email_otp_codes_email_purpose", "email_otp_codes", ["email", "purpose"])
    op.create_index(
        "ix_email_otp_codes_user_purpose_created",
        "email_otp_codes",
        ["user_id", "purpose", "created_at"],
    )
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON email_otp_codes TO erp_app;
          END IF;
        END$$;
        """
    )


def downgrade() -> None:
    op.drop_table("email_otp_codes")
