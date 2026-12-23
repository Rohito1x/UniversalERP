"""Real health, readiness, and worker probe endpoints under /api/v1/health."""

from __future__ import annotations

import time
from datetime import UTC, datetime

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel

from app.core.logging import get_logger
from app.database.health import check_database, check_redis
from app.workers.celery_app import celery_app

logger = get_logger(__name__)

router = APIRouter(prefix="/health", tags=["Health"])


class LivenessResponse(BaseModel):
    status: str
    timestamp: str


class ComponentHealth(BaseModel):
    healthy: bool
    latency_ms: float
    detail: str | None = None
    error: str | None = None


class ReadinessResponse(BaseModel):
    status: str
    timestamp: str
    checks: dict[str, ComponentHealth]


class WorkerHealthResponse(BaseModel):
    status: str
    workers_responding: int
    latency_ms: float
    timestamp: str
    error: str | None = None


@router.get(
    "/live",
    response_model=LivenessResponse,
    summary="Process liveness probe",
)
def liveness() -> LivenessResponse:
    """Confirm the FastAPI process is alive and serving requests."""
    return LivenessResponse(
        status="ok",
        timestamp=datetime.now(tz=UTC).isoformat(),
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
    summary="Dependency readiness probe",
)
def readiness(response: Response) -> ReadinessResponse:
    """Verify PostgreSQL (with Alembic revision) and Redis connectivity."""
    db_status = check_database()
    redis_status = check_redis()

    checks = {
        "database": ComponentHealth(
            healthy=db_status.healthy,
            latency_ms=db_status.latency_ms,
            detail=db_status.detail,
            error=db_status.error,
        ),
        "redis": ComponentHealth(
            healthy=redis_status.healthy,
            latency_ms=redis_status.latency_ms,
            detail=redis_status.detail,
            error=redis_status.error,
        ),
    }

    all_healthy = db_status.healthy and redis_status.healthy
    if not all_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ok" if all_healthy else "degraded",
        timestamp=datetime.now(tz=UTC).isoformat(),
        checks=checks,
    )


@router.get(
    "/worker",
    response_model=WorkerHealthResponse,
    responses={503: {"model": WorkerHealthResponse}},
    summary="Celery worker ping probe",
)
def worker_health(
    response: Response,
    timeout: float = Query(default=1.5, ge=0.2, le=5.0),
) -> WorkerHealthResponse:
    """Ping active Celery workers via the configured broker."""
    started = time.perf_counter()
    try:
        replies = celery_app.control.inspect(timeout=timeout).ping() or {}
        count = len(replies)
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        if count == 0:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return WorkerHealthResponse(
                status="unavailable",
                workers_responding=0,
                latency_ms=latency_ms,
                timestamp=datetime.now(tz=UTC).isoformat(),
                error="No Celery workers responded to ping.",
            )
        return WorkerHealthResponse(
            status="ok",
            workers_responding=count,
            latency_ms=latency_ms,
            timestamp=datetime.now(tz=UTC).isoformat(),
        )
    except Exception as exc:
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.warning("health_check_worker_failed", exc_type=type(exc).__name__)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return WorkerHealthResponse(
            status="unavailable",
            workers_responding=0,
            latency_ms=latency_ms,
            timestamp=datetime.now(tz=UTC).isoformat(),
            error="Celery broker inspection failed.",
        )
