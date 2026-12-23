"""RLS-scoped Celery task for scheduled BI data warehouse ETL refresh."""

from __future__ import annotations

import uuid

from app.bi.service import run_bi_etl_pipeline
from app.core.logging import get_logger
from app.workers.celery_app import celery_app
from app.workers.tenant_task import tenant_task_session

logger = get_logger("app.workers.bi")


@celery_app.task(name="app.workers.tasks.bi.refresh_tenant_bi_warehouse")
def refresh_tenant_bi_warehouse(tenant_id: str) -> dict[str, int | str]:
    with tenant_task_session(tenant_id) as session:
        run = run_bi_etl_pipeline(session, tenant_id=uuid.UUID(tenant_id))
        logger.info("bi_etl_refresh_complete", tenant_id=tenant_id, rows=run.rows_processed)
        return {"status": run.status, "rows_processed": run.rows_processed}
