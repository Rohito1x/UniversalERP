"""Shared pytest fixtures for unit and integration test suites."""

from __future__ import annotations

import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.database.redis import reset_redis_client
from app.database.session import reset_database_state
from app.main import create_app


@pytest.fixture(autouse=True)
def _reset_caches() -> Generator[None]:
    get_settings.cache_clear()
    yield
    reset_database_state()
    reset_redis_client()
    get_settings.cache_clear()


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        environment="test",
        debug=False,
        log_json=True,
        secret_key="test-only-secret-key-at-least-thirty-two-chars",  # type: ignore[arg-type]
        database_url="postgresql+psycopg://erp_app:erp_app@localhost:5432/test_erp",  # type: ignore[arg-type]
        redis_url="redis://localhost:6379/0",  # type: ignore[arg-type]
    )


@pytest.fixture
def client(test_settings: Settings) -> Generator[TestClient]:
    app = create_app(test_settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def use_external_services() -> bool:
    return os.getenv("TEST_USE_EXTERNAL_SERVICES", "0") == "1"
