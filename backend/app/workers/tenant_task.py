"""Tenant-scoped transaction context manager for Celery background jobs.

Ensures every background task handling tenant data validates the tenant UUID,
sets transaction-local PostgreSQL RLS context, verifies the tenant is active,
and guarantees rollback/reset on exit.
"""

from __future__ import annotations

import uuid
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.request_context import set_bound_tenant_id
from app.database.session import get_session_factory
from app.database.tenant_context import set_tenant_context, validate_tenant_uuid
from app.tenants.models import Tenant


class TenantTaskContextError(Exception):
    """Raised when a background job cannot establish a valid active tenant context."""


@contextmanager
def tenant_task_session(tenant_id: str | uuid.UUID) -> Generator[Session]:
    """Yield an RLS-isolated SQLAlchemy session verified against an active tenant."""
    try:
        parsed_tid = validate_tenant_uuid(tenant_id)
    except (ValueError, TypeError) as exc:
        raise TenantTaskContextError("Invalid tenant identifier for background task.") from exc

    session = get_session_factory()()
    try:
        set_tenant_context(session, parsed_tid)
        set_bound_tenant_id(str(parsed_tid))

        tenant = session.execute(select(Tenant).where(Tenant.id == parsed_tid)).scalar_one_or_none()
        if tenant is None:
            raise TenantTaskContextError("Tenant was not found or inaccessible under RLS.")
        if tenant.status != "active":
            raise TenantTaskContextError("Tenant is suspended or inactive.")

        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        set_bound_tenant_id(None)
        session.close()
