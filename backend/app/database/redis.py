"""Redis client factory and mandatory tenant/system key namespacing helpers."""

from __future__ import annotations

import uuid
from functools import lru_cache

import redis

from app.core.config import get_settings


def _sanitize_segment(segment: str) -> str:
    cleaned = segment.strip()
    if not cleaned or ":" in cleaned or any(ch.isspace() for ch in cleaned):
        raise ValueError(f"Invalid Redis key segment: {segment!r}")
    return cleaned


def build_tenant_key(tenant_id: str | uuid.UUID, *parts: str) -> str:
    """Construct a tenant-scoped Redis key: ``erp:{env}:t:{tenant_uuid}:{parts...}``."""
    settings = get_settings()
    parsed = tenant_id if isinstance(tenant_id, uuid.UUID) else uuid.UUID(str(tenant_id))
    if not parts:
        raise ValueError("At least one key part is required after tenant_id")
    safe_parts = [_sanitize_segment(part) for part in parts]
    return ":".join(
        [settings.redis_key_prefix, settings.environment, "t", str(parsed), *safe_parts]
    )


def build_system_key(*parts: str) -> str:
    """Construct a platform/system-scoped Redis key: ``erp:{env}:sys:{parts...}``."""
    settings = get_settings()
    if not parts:
        raise ValueError("At least one key part is required")
    safe_parts = [_sanitize_segment(part) for part in parts]
    return ":".join([settings.redis_key_prefix, settings.environment, "sys", *safe_parts])


@lru_cache(maxsize=1)
def get_redis_client() -> redis.Redis:
    settings = get_settings()
    return redis.Redis.from_url(
        settings.redis_url.get_secret_value(),
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3,
    )


def reset_redis_client() -> None:
    if get_redis_client.cache_info().currsize:
        get_redis_client().close()
    get_redis_client.cache_clear()
