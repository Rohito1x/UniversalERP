"""RLS-scoped Celery background tasks for Phase 9 SLA sweeps and overdue follow-up alerts."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.logging import get_logger
from app.crm.automation_service import emit_automation_event
from app.crm.engagement_models import CrmTask
from app.crm.support_service import run_sla_breach_sweep
from app.workers.celery_app import celery_app
from app.workers.tenant_task import tenant_task_session

logger = get_logger("app.workers.crm")


@celery_app.task(name="app.workers.tasks.crm.sweep_tenant_sla_breaches")
def sweep_tenant_sla_breaches(tenant_id: str) -> dict[str, int | str]:
    with tenant_task_session(tenant_id) as session:
        breached = run_sla_breach_sweep(session, uuid.UUID(tenant_id))
        logger.info("crm_sla_sweep_complete", tenant_id=tenant_id, breached=breached)
        return {"status": "ok", "breached": breached}


@celery_app.task(name="app.workers.tasks.crm.sweep_overdue_followups")
def sweep_overdue_followups(tenant_id: str) -> dict[str, int | str]:
    tid = uuid.UUID(tenant_id)
    now = datetime.now(tz=UTC)
    with tenant_task_session(tenant_id) as session:
        tasks = (
            session.execute(
                select(CrmTask).where(
                    CrmTask.tenant_id == tid,
                    CrmTask.status.in_(("open", "in_progress")),
                    CrmTask.due_at.is_not(None),
                    CrmTask.due_at < now,
                )
            )
            .scalars()
            .all()
        )
        for t in tasks:
            emit_automation_event(
                session,
                tenant_id=tid,
                trigger_event="followup.overdue",
                event_data={
                    "task_id": str(t.id),
                    "owner_user_id": str(t.assigned_user_id) if t.assigned_user_id else None,
                },
                idempotency_key=f"followup.overdue:{t.id}:{now.date().isoformat()}",
            )
        session.commit()
        return {"status": "ok", "overdue_checked": len(tasks)}
