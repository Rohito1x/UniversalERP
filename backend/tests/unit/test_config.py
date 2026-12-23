"""Unit tests for Settings validation and production safety guards."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_defaults_are_nepal_first() -> None:
    cfg = Settings()
    assert cfg.default_country_code == "NP"
    assert cfg.default_currency_code == "NPR"
    assert cfg.default_timezone == "Asia/Kathmandu"
    assert cfg.api_v1_prefix == "/api/v1"


def test_secret_fields_are_masked_in_repr() -> None:
    cfg = Settings(
        secret_key="super-secret-value-never-leak-in-logs-12345",  # type: ignore[arg-type]
        database_url="postgresql+psycopg://u:dbpass@localhost:5432/db",  # type: ignore[arg-type]
        redis_url="redis://:redispass@localhost:6379/0",  # type: ignore[arg-type]
    )
    rendered = repr(cfg)
    assert "super-secret-value" not in rendered
    assert "dbpass" not in rendered
    assert "redispass" not in rendered


def test_cors_rejects_wildcard_origin() -> None:
    with pytest.raises(ValidationError, match="Wildcard"):
        Settings(cors_origins="https://app.example.com, *")


def test_production_rejects_debug_enabled() -> None:
    with pytest.raises(ValidationError, match="DEBUG must be false"):
        Settings(
            environment="production",
            debug=True,
            secret_key="a" * 40,  # type: ignore[arg-type]
        )


def test_production_rejects_short_or_placeholder_secret() -> None:
    with pytest.raises(ValidationError, match="at least 32"):
        Settings(
            environment="production",
            cookie_secure=True,
            secret_key="too-short",  # type: ignore[arg-type]
        )

    with pytest.raises(ValidationError, match="strong random value"):
        Settings(
            environment="production",
            cookie_secure=True,
            secret_key="CHANGE_ME_LOCAL_DEV_SECRET_KEY_AT_LEAST_32_CHARS",  # type: ignore[arg-type]
        )


def test_production_disables_api_docs() -> None:
    cfg = Settings(
        environment="production",
        cookie_secure=True,
        enable_api_docs=True,
        secret_key="9f8e7d6c5b4a392817263544536271809a8b7c6d",  # type: ignore[arg-type]
    )
    assert cfg.docs_enabled is False


def test_empty_optional_env_strings_normalize_to_none() -> None:
    cfg = Settings(
        cookie_domain="",
        clamav_host="   ",
        brevo_sender_email="",
        celery_broker_url="",  # type: ignore[arg-type]
        celery_result_backend="   ",  # type: ignore[arg-type]
        jwt_secret_key="",  # type: ignore[arg-type]
        redis_url="rediss://:pw@upstash.example.io:6379",  # type: ignore[arg-type]
        secret_key="9f8e7d6c5b4a392817263544536271809a8b7c6d",  # type: ignore[arg-type]
    )
    assert cfg.cookie_domain is None
    assert cfg.clamav_host is None
    assert cfg.brevo_sender_email is None
    assert cfg.resolved_celery_broker_url == "rediss://:pw@upstash.example.io:6379"
    assert cfg.resolved_celery_result_backend == "rediss://:pw@upstash.example.io:6379"
    assert cfg.resolved_jwt_secret == "9f8e7d6c5b4a392817263544536271809a8b7c6d"
