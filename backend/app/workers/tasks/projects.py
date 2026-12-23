"""RLS-scoped Celery task for idempotent recurring project task generation."""

from __future__ import annotations

import uuid

from app.core.logging import get_logger
from app.projects.service import run_recurring_tasks_for_tenant
from app.workers.celery_app import celery_app
from app.workers.tenant_task import tenant_task_session

logger = get_logger("app.workers.projects")


@celery_app.task(name="app.workers.tasks.projects.generate_recurring_tasks")
def generate_recurring_tasks(tenant_id: str) -> dict[str, int | str]:
    with tenant_task_session(tenant_id) as session:
        count = run_recurring_tasks_for_tenant(session, uuid.UUID(tenant_id))
        logger.info("pm_recurring_tasks_generated", tenant_id=tenant_id, count=count)
        return {"status": "ok", "created": count}
