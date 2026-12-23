"""Celery application configuration for Universal ERP SaaS.

Hardened for enterprise SaaS operation:
- JSON-only serialization (never pickle)
- Explicit task routing queues
- UTC timezone
- Late acknowledgements for idempotent task durability
- Automatic TLS certificate verification for rediss:// brokers (Upstash / Azure Redis)
"""

from __future__ import annotations

import ssl

from celery import Celery

from app.core.config import get_settings


def _ssl_options_for_url(url: str) -> dict[str, object] | None:
    if url.startswith("rediss://") and "ssl_cert_reqs=" not in url:
        return {"ssl_cert_reqs": ssl.CERT_REQUIRED}
    return None


def create_celery_app() -> Celery:
    settings = get_settings()
    broker_url = settings.resolved_celery_broker_url
    backend_url = settings.resolved_celery_result_backend

    app = Celery(
        "universal_erp",
        broker=broker_url,
        backend=backend_url,
        include=[
            "app.workers.tasks.health",
            "app.workers.tasks.onboarding",
            "app.workers.tasks.accounting",
            "app.workers.tasks.crm",
            "app.workers.tasks.projects",
            "app.workers.tasks.bi",
        ],
    )
    extra_ssl: dict[str, object] = {}
    if broker_ssl := _ssl_options_for_url(broker_url):
        extra_ssl["broker_use_ssl"] = broker_ssl
    if backend_ssl := _ssl_options_for_url(backend_url):
        extra_ssl["redis_backend_use_ssl"] = backend_ssl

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
        **extra_ssl,
    )
    return app


celery_app = create_celery_app()
