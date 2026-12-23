"""Real dependency health probes for PostgreSQL, Alembic schema, and Redis."""

from __future__ import annotations

import time
from dataclasses import dataclass

from sqlalchemy import text

from app.core.logging import get_logger
from app.database.redis import get_redis_client
from app.database.session import get_engine

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DependencyStatus:
    healthy: bool
    latency_ms: float
    detail: str | None = None
    error: str | None = None


def check_database() -> DependencyStatus:
    """Execute ``SELECT 1`` and inspect current Alembic revision if present."""
    started = time.perf_counter()
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            revision = conn.execute(
                text(
                    "SELECT CASE WHEN to_regclass('public.alembic_version') IS NOT NULL "
                    "THEN (SELECT version_num FROM public.alembic_version LIMIT 1) "
                    "ELSE NULL END"
                )
            ).scalar_one_or_none()
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        if revision is None:
            return DependencyStatus(
                healthy=False,
                latency_ms=latency_ms,
                detail="no_alembic_revision",
                error="Database migrations have not been applied.",
            )
        return DependencyStatus(healthy=True, latency_ms=latency_ms, detail=str(revision))
    except Exception as exc:
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        # Never expose raw DSNs, hostnames, or SQL credentials to API callers.
        logger.warning("health_check_database_failed", exc_type=type(exc).__name__)
        return DependencyStatus(
            healthy=False,
            latency_ms=latency_ms,
            error="Database connectivity check failed.",
        )


def check_redis() -> DependencyStatus:
    """Execute Redis ``PING`` with bounded timeouts."""
    started = time.perf_counter()
    try:
        client = get_redis_client()
        ok = bool(client.ping())
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        return DependencyStatus(
            healthy=ok,
            latency_ms=latency_ms,
            detail="pong" if ok else "unexpected_response",
            error=None if ok else "Redis ping returned unexpected response.",
        )
    except Exception as exc:
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.warning("health_check_redis_failed", exc_type=type(exc).__name__)
        return DependencyStatus(
            healthy=False,
            latency_ms=latency_ms,
            error="Redis connectivity check failed.",
        )
