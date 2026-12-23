"""Redis-backed rate limiting and per-account brute-force lockout protection."""

from __future__ import annotations

import hashlib

from fastapi import status
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.database.redis import build_system_key, get_redis_client

logger = get_logger("app.auth.rate_limit")


def _safe_identifier_hash(identifier: str) -> str:
    return hashlib.sha256(identifier.strip().lower().encode("utf-8")).hexdigest()[:24]


def _increment_window(key: str, window_seconds: int) -> int:
    try:
        client = get_redis_client()
        pipe = client.pipeline(transaction=True)
        pipe.incr(key)
        pipe.expire(key, window_seconds, nx=True)
        results = pipe.execute()
        return int(results[0])
    except RedisError as exc:
        logger.error("auth_rate_limit_redis_unavailable", exc_type=type(exc).__name__)
        raise AppError(
            code="SERVICE_UNAVAILABLE",
            message="Authentication rate limiting service is temporarily unavailable.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc


def enforce_ip_rate_limit(
    scope: str, ip_address: str, *, max_attempts: int, window_seconds: int
) -> None:
    """Enforce per-IP fixed-window rate limit for auth endpoints."""
    ip_hash = _safe_identifier_hash(ip_address or "unknown")
    key = build_system_key("rl", scope, ip_hash)
    count = _increment_window(key, window_seconds)
    if count > max_attempts:
        raise AppError(
            code="RATE_LIMIT_EXCEEDED",
            message="Too many requests. Please wait before trying again.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )


def check_account_lockout(normalized_email: str) -> bool:
    """Return True if the normalized email is temporarily locked out due to failed logins."""
    settings = get_settings()
    key = build_system_key("lockout", _safe_identifier_hash(normalized_email))
    try:
        client = get_redis_client()
        raw = client.get(key)
        if raw is None:
            return False
        return int(str(raw)) >= settings.account_lockout_max_failures
    except RedisError as exc:
        logger.error("auth_lockout_redis_unavailable", exc_type=type(exc).__name__)
        raise AppError(
            code="SERVICE_UNAVAILABLE",
            message="Authentication protection service is temporarily unavailable.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc


def record_failed_login(normalized_email: str) -> int:
    settings = get_settings()
    key = build_system_key("lockout", _safe_identifier_hash(normalized_email))
    return _increment_window(key, settings.account_lockout_duration_seconds)


def clear_failed_logins(normalized_email: str) -> None:
    key = build_system_key("lockout", _safe_identifier_hash(normalized_email))
    try:
        get_redis_client().delete(key)
    except RedisError as exc:
        logger.warning("auth_lockout_clear_failed", exc_type=type(exc).__name__)
