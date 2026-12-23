"""Initial Phase 1 foundation schema.

Creates `system_metadata` table to verify Alembic DDL, read/write health,
and least-privilege role permissions before Phase 2 auth/multi-tenant tables.

Revision ID: 0001_initial_foundation
Revises:
Create Date: 2026-12-22 16:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_foundation"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "system_metadata",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", sa.String(length=500), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("key", name="pk_system_metadata"),
    )

    op.execute(
        """
        INSERT INTO system_metadata (key, value, description) VALUES
            ('platform_phase', '1', 'Current completed foundation phase'),
            ('schema_baseline', '0001_initial_foundation', 'Initial Alembic foundation revision'),
            ('default_country_code', 'NP', 'Initial target country configuration'),
            ('default_currency_code', 'NPR', 'Initial default currency')
        ON CONFLICT (key) DO NOTHING;
        """
    )


def downgrade() -> None:
    op.drop_table("system_metadata")
