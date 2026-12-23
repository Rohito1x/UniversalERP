"""Integration tests using real PostgreSQL 17 and Redis 7 via Testcontainers.

Set ``TEST_USE_EXTERNAL_SERVICES=1`` to run against DATABASE_URL / MIGRATION_DATABASE_URL /
REDIS_URL already provided by CI or Docker Compose.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import SystemMetadata
from app.database.redis import reset_redis_client
from app.database.session import get_session_factory, reset_database_state
from app.database.tenant_context import (
    clear_tenant_context,
    get_current_tenant_context,
    set_tenant_context,
)
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[2]


def _normalize_psycopg_url(raw_url: str) -> str:
    if raw_url.startswith("postgresql+psycopg2://"):
        return raw_url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    if raw_url.startswith("postgresql://"):
        return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_url


def _alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


@pytest.fixture(scope="module")
def service_urls() -> Generator[tuple[str, str]]:
    if os.getenv("TEST_USE_EXTERNAL_SERVICES", "0") == "1":
        db_url = os.getenv("MIGRATION_DATABASE_URL") or os.environ["DATABASE_URL"]
        redis_url = os.environ["REDIS_URL"]
        yield _normalize_psycopg_url(db_url), redis_url
        return

    from testcontainers.postgres import PostgresContainer
    from testcontainers.redis import RedisContainer

    with (
        PostgresContainer("postgres:17-alpine") as pg,
        RedisContainer("redis:7-alpine") as rds,
    ):
        db_url = _normalize_psycopg_url(pg.get_connection_url())
        redis_host = rds.get_container_host_ip()
        redis_port = rds.get_exposed_port(6379)
        redis_url = f"redis://{redis_host}:{redis_port}/0"
        yield db_url, redis_url


@pytest.mark.integration
def test_migrations_roundtrip_and_ready_endpoint(
    service_urls: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_url, redis_url = service_urls
    alembic_cfg = _alembic_config(db_url)

    # Full forward -> backward -> forward verification on real PostgreSQL 17
    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")

    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("SECRET_KEY", "integration-test-secret-key-thirty-two-plus-chars")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("REDIS_URL", redis_url)
    get_settings.cache_clear()
    reset_database_state()
    reset_redis_client()

    # Verify seeded metadata row via SQLAlchemy 2.x ORM
    session_factory = get_session_factory()
    session: Session = session_factory()
    try:
        meta_row = session.get(SystemMetadata, "default_currency_code")
        assert meta_row is not None
        assert meta_row.value == "NPR"
        row_count = session.execute(text("SELECT count(*) FROM system_metadata")).scalar_one()
        assert row_count >= 4
    finally:
        session.close()

    # Verify /api/v1/health/ready reports real database revision and Redis pong
    app = create_app(get_settings())
    with TestClient(app) as client:
        resp = client.get("/api/v1/health/ready")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["checks"]["database"]["healthy"] is True
        assert body["checks"]["database"]["detail"] == "0015_brevo_email_otp_auth"
        assert body["checks"]["redis"]["healthy"] is True
        assert body["checks"]["redis"]["detail"] == "pong"


@pytest.mark.integration
def test_transaction_local_tenant_context_resets_across_transactions(
    service_urls: tuple[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_url, redis_url = service_urls
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("REDIS_URL", redis_url)
    get_settings.cache_clear()
    reset_database_state()

    session_factory = get_session_factory()
    tenant_a = uuid.uuid4()

    with session_factory() as session:
        assert get_current_tenant_context(session) is None
        set_tenant_context(session, tenant_a)
        assert get_current_tenant_context(session) == str(tenant_a)
        clear_tenant_context(session)
        assert get_current_tenant_context(session) is None
        set_tenant_context(session, tenant_a)
        session.commit()

        # After commit, a brand-new transaction on a pooled connection MUST NOT retain tenant_a.
        assert get_current_tenant_context(session) is None
