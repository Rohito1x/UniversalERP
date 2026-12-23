"""Foundation health-check Celery task."""

from __future__ import annotations

from datetime import UTC, datetime

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.tasks.health.ping")
def ping() -> dict[str, str]:
    """Minimal diagnostic task confirming broker → worker → result backend roundtrip."""
    return {
        "status": "pong",
        "timestamp": datetime.now(tz=UTC).isoformat(),
    }
