"""Outbox event dispatcher Celery task for reliable post-commit onboarding notifications."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.business.models import OutboxEvent
from app.core.logging import get_logger
from app.workers.celery_app import celery_app
from app.workers.tenant_task import tenant_task_session

logger = get_logger("app.workers.onboarding")


@celery_app.task(name="app.workers.tasks.onboarding.dispatch_outbox_event")
def dispatch_outbox_event(tenant_id: str, outbox_event_id: str) -> dict[str, str]:
    """Process one outbox event inside an RLS-scoped active tenant transaction."""
    event_uuid = uuid.UUID(outbox_event_id)
    with tenant_task_session(tenant_id) as session:
        event = session.get(OutboxEvent, event_uuid)
        if event is None:
            return {"status": "missing"}
        if event.status == "processed":
            return {"status": "already_processed"}
        event.attempts += 1
        # Live Email/SMS/Push dispatch channels arrive in Phase 8-9 Notifications.
        logger.info(
            "outbox_event_processed",
            tenant_id=tenant_id,
            event_type=event.event_type,
            event_id=outbox_event_id,
        )
        event.status = "processed"
        event.processed_at = datetime.now(tz=UTC)
        return {"status": "processed", "event_type": event.event_type}
