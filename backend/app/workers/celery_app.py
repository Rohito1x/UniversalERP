"""Celery application configuration for Universal ERP SaaS.

Hardened for enterprise SaaS operation:
- JSON-only serialization (never pickle)
- Explicit task routing queues
- UTC timezone
- Late acknowledgements for idempotent task durability
"""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings


def create_celery_app() -> Celery:
    settings = get_settings()
    app = Celery(
        "universal_erp",
        broker=settings.resolved_celery_broker_url,
        backend=settings.resolved_celery_result_backend,
        include=[
            "app.workers.tasks.health",
            "app.workers.tasks.onboarding",
            "app.workers.tasks.accounting",
            "app.workers.tasks.crm",
            "app.workers.tasks.projects",
            "app.workers.tasks.bi",
        ],
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        result_expires=3600,
        task_default_queue="default",
        task_routes={
            "app.workers.tasks.health.*": {"queue": "health"},
        },
        # Never leak raw broker passwords inside Celery inspect logs.
        worker_hijack_root_logger=False,
    )
    return app


celery_app = create_celery_app()
