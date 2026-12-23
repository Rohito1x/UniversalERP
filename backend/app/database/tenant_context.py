"""Transaction-local PostgreSQL tenant & user context helpers for RLS enforcement.

Uses ``set_config('app.current_tenant_id', :tid, true)`` and
``set_config('app.current_user_id', :uid, true)`` so PostgreSQL automatically clears
values when the transaction ends (safe with connection pooling and PgBouncer).
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

TENANT_GUC_NAME = "app.current_tenant_id"
USER_GUC_NAME = "app.current_user_id"
ADMIN_MODE_GUC_NAME = "app.current_admin_mode"


def validate_tenant_uuid(tenant_id: str | uuid.UUID) -> uuid.UUID:
    """Validate and coerce tenant identifier into a strict UUID instance."""
    if isinstance(tenant_id, uuid.UUID):
        return tenant_id
    return uuid.UUID(str(tenant_id))


def set_tenant_context(session: Session, tenant_id: str | uuid.UUID) -> uuid.UUID:
    """Bind ``tenant_id`` strictly to the current PostgreSQL transaction."""
    parsed = validate_tenant_uuid(tenant_id)
    session.execute(
        text("SELECT set_config(:guc_name, :tenant_id, true)"),
        {"guc_name": TENANT_GUC_NAME, "tenant_id": str(parsed)},
    )
    return parsed


def clear_tenant_context(session: Session) -> None:
    """Explicitly clear the transaction-local tenant GUC."""
    session.execute(
        text("SELECT set_config(:guc_name, '', true)"),
        {"guc_name": TENANT_GUC_NAME},
    )


def get_current_tenant_context(session: Session) -> str | None:
    """Read back the transaction-local tenant GUC (returns None if unset/empty)."""
    value = session.execute(
        text("SELECT NULLIF(current_setting(:guc_name, true), '')"),
        {"guc_name": TENANT_GUC_NAME},
    ).scalar_one_or_none()
    return str(value) if value is not None else None


def set_user_context(session: Session, user_id: str | uuid.UUID) -> uuid.UUID:
    """Bind ``user_id`` strictly to the current PostgreSQL transaction."""
    parsed = validate_tenant_uuid(user_id)
    session.execute(
        text("SELECT set_config(:guc_name, :user_id, true)"),
        {"guc_name": USER_GUC_NAME, "user_id": str(parsed)},
    )
    return parsed


def clear_user_context(session: Session) -> None:
    """Explicitly clear the transaction-local user GUC."""
    session.execute(
        text("SELECT set_config(:guc_name, '', true)"),
        {"guc_name": USER_GUC_NAME},
    )


def get_current_user_context(session: Session) -> str | None:
    """Read back the transaction-local user GUC (returns None if unset/empty)."""
    value = session.execute(
        text("SELECT NULLIF(current_setting(:guc_name, true), '')"),
        {"guc_name": USER_GUC_NAME},
    ).scalar_one_or_none()
    return str(value) if value is not None else None


def set_platform_admin_context(session: Session, admin_user_id: str | uuid.UUID) -> uuid.UUID:
    """Enable transaction-local audited platform admin context.

    PostgreSQL verifies ``app_is_platform_admin()`` directly against
    ``users.is_platform_admin = true`` for ``app_current_user_id()`` — setting the
    GUC alone cannot elevate a non-admin user.
    """
    parsed = set_user_context(session, admin_user_id)
    session.execute(
        text("SELECT set_config(:guc_name, 'on', true)"),
        {"guc_name": ADMIN_MODE_GUC_NAME},
    )
    return parsed


def clear_platform_admin_context(session: Session) -> None:
    session.execute(
        text("SELECT set_config(:guc_name, 'off', true)"),
        {"guc_name": ADMIN_MODE_GUC_NAME},
    )
    clear_user_context(session)
