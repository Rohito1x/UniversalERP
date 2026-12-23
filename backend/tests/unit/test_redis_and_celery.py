"""Unit tests for Redis tenant key namespacing, tenant UUID validation, and Celery hardening."""

from __future__ import annotations

import uuid

import pytest

from app.database.redis import build_system_key, build_tenant_key
from app.database.tenant_context import validate_tenant_uuid
from app.workers.celery_app import _ssl_options_for_url, celery_app
from app.workers.tasks.health import ping


def test_tenant_redis_keys_are_isolated_and_validated() -> None:
    tenant_a = uuid.uuid4()
    tenant_b = uuid.uuid4()
    key_a = build_tenant_key(tenant_a, "rate_limit", "login")
    key_b = build_tenant_key(tenant_b, "rate_limit", "login")
    assert key_a != key_b
    assert f":t:{tenant_a}:" in key_a
    assert f":t:{tenant_b}:" in key_b

    with pytest.raises(ValueError):
        build_tenant_key("not-a-uuid", "cache", "x")
    with pytest.raises(ValueError):
        build_tenant_key(tenant_a, "bad:segment")
    with pytest.raises(ValueError):
        build_tenant_key(tenant_a)


def test_system_redis_key_uses_sys_namespace() -> None:
    key = build_system_key("health", "probe")
    assert ":sys:health:probe" in key


def test_validate_tenant_uuid_accepts_uuid_and_str() -> None:
    tid = uuid.uuid4()
    assert validate_tenant_uuid(tid) == tid
    assert validate_tenant_uuid(str(tid)) == tid
    with pytest.raises(ValueError):
        validate_tenant_uuid("12345")


def test_celery_uses_json_only_serialization_and_utc() -> None:
    assert celery_app.conf.task_serializer == "json"
    assert celery_app.conf.result_serializer == "json"
    assert celery_app.conf.accept_content == ["json"]
    assert celery_app.conf.enable_utc is True
    assert celery_app.conf.task_acks_late is True
    assert "pickle" not in celery_app.conf.accept_content


def test_celery_ping_task_executes_locally() -> None:
    result = ping()
    assert result["status"] == "pong"
    assert "timestamp" in result


def test_celery_rediss_auto_configures_tls() -> None:
    import ssl

    assert _ssl_options_for_url("redis://localhost:6379/0") is None
    assert _ssl_options_for_url("rediss://:tok@host.upstash.io:6379?ssl_cert_reqs=required") is None
    assert _ssl_options_for_url("rediss://:tok@host.upstash.io:6379") == {
        "ssl_cert_reqs": ssl.CERT_REQUIRED
    }
