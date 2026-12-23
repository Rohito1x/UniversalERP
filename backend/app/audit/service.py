"""Tenant-scoped audit event recording service (executes strictly under RLS)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.audit.models import TenantAuditEvent
from app.core.request_context import get_request_id


def record_tenant_event(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> TenantAuditEvent:
    """Append an audit event inside the caller's active RLS-scoped transaction."""
    event = TenantAuditEvent(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        event_metadata=metadata or {},
        request_id=get_request_id(),
    )
    session.add(event)
    session.flush()
    return event
