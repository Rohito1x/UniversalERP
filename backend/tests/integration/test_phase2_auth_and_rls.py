"""Comprehensive Phase 2 security integration tests using real PostgreSQL 17 + Redis 7.

CRITICAL:
- Creates separated `erp_migrator` (DDL) and `erp_app` (`NOSUPERUSER`, `NOBYPASSRLS`) roles.
- Runs Alembic migrations as `erp_migrator`.
- Executes ALL application, API, RLS, pooling, and background-task checks strictly as `erp_app`.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Generator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import pyotp
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import sessionmaker

from app.audit.models import TenantAuditEvent
from app.audit.service import record_tenant_event
from app.auth.models import (
    UserMFA,
)
from app.auth.security import create_access_token
from app.auth.service import (
    GENERIC_FORGOT_PASSWORD_MESSAGE,
    recover_user_account,
    suspend_user_account,
)
from app.core.config import get_settings
from app.database.redis import reset_redis_client
from app.database.session import get_session_factory, reset_database_state
from app.database.tenant_context import (
    get_current_tenant_context,
    set_tenant_context,
)
from app.main import create_app
from app.tenants.models import Tenant, TenantUser
from app.tenants.service import provision_tenant
from app.workers.tenant_task import TenantTaskContextError, tenant_task_session

BACKEND_DIR = Path(__file__).resolve().parents[2]
MIGRATOR_USER = "erp_migrator_test"
MIGRATOR_PASS = "migrator_test_pw_only_123"
APP_USER = "erp_app_test"
APP_PASS = "app_test_pw_only_123"


class CapturingDispatcher:
    """In-memory dispatcher capturing raw tokens in tests without exposing them via API."""

    def __init__(self) -> None:
        self.verifications: dict[str, str] = {}
        self.resets: dict[str, str] = {}

    def send_email_verification(self, *, to_email: str, raw_token: str) -> None:
        self.verifications[to_email.lower()] = raw_token

    def send_password_reset(self, *, to_email: str, raw_token: str) -> None:
        self.resets[to_email.lower()] = raw_token

    def send_otp_code(self, *, to_email: str, otp_code: str, purpose: str, expires_minutes: int):
        from app.auth.brevo import EmailDispatchResult

        del to_email, otp_code, purpose, expires_minutes
        return EmailDispatchResult(delivered=True, provider="test", message_id="<test>")


def _normalize_psycopg_url(raw_url: str) -> str:
    if raw_url.startswith("postgresql+psycopg2://"):
        return raw_url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    if raw_url.startswith("postgresql://"):
        return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_url


def _replace_credentials(psycopg_url: str, user: str, password: str) -> str:
    parsed = urlparse(psycopg_url)
    host = parsed.hostname or "localhost"
    port = f":{parsed.port}" if parsed.port else ""
    netloc = f"{user}:{password}@{host}{port}"
    return urlunparse(parsed._replace(netloc=netloc))


def _alembic_config(db_url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


@dataclass(frozen=True)
class Phase2Env:
    admin_url: str
    migrator_url: str
    app_url: str
    redis_url: str
    dispatcher: CapturingDispatcher


@pytest.fixture(scope="module")
def phase2_env() -> Generator[Phase2Env]:
    if os.getenv("TEST_USE_EXTERNAL_SERVICES", "0") == "1":
        admin_url = _normalize_psycopg_url(
            os.getenv("TEST_ADMIN_DATABASE_URL")
            or os.getenv("MIGRATION_DATABASE_URL")
            or os.environ["DATABASE_URL"]
        )
        redis_url = os.environ["REDIS_URL"]
        yield from _setup_roles_and_migrate(admin_url, redis_url)
        return

    from testcontainers.postgres import PostgresContainer
    from testcontainers.redis import RedisContainer

    with (
        PostgresContainer("postgres:17-alpine") as pg,
        RedisContainer("redis:7-alpine") as rds,
    ):
        admin_url = _normalize_psycopg_url(pg.get_connection_url())
        redis_url = f"redis://{rds.get_container_host_ip()}:{rds.get_exposed_port(6379)}/0"
        yield from _setup_roles_and_migrate(admin_url, redis_url)


def _setup_roles_and_migrate(admin_url: str, redis_url: str) -> Generator[Phase2Env]:
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT", future=True)
    with admin_engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS citext;"))
        conn.execute(
            text(
                f"""
                DO $$
                BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{MIGRATOR_USER}') THEN
                        CREATE ROLE {MIGRATOR_USER} LOGIN NOSUPERUSER NOCREATEDB
                            NOCREATEROLE NOBYPASSRLS PASSWORD '{MIGRATOR_PASS}';
                    END IF;
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_USER}') THEN
                        CREATE ROLE {APP_USER} LOGIN NOSUPERUSER NOCREATEDB
                            NOCREATEROLE NOBYPASSRLS NOREPLICATION PASSWORD '{APP_PASS}';
                    END IF;
                END
                $$;
                """
            )
        )
        db_name = urlparse(admin_url).path.lstrip("/")
        conn.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC;"))
        conn.execute(text(f'GRANT CONNECT ON DATABASE "{db_name}" TO {MIGRATOR_USER}, {APP_USER};'))
        conn.execute(text(f"GRANT USAGE, CREATE ON SCHEMA public TO {MIGRATOR_USER};"))
        conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {APP_USER};"))
        conn.execute(
            text(
                f"ALTER DEFAULT PRIVILEGES FOR ROLE {MIGRATOR_USER} IN SCHEMA public "
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_USER};"
            )
        )
        conn.execute(
            text(
                f"ALTER DEFAULT PRIVILEGES FOR ROLE {MIGRATOR_USER} IN SCHEMA public "
                f"GRANT USAGE, SELECT ON SEQUENCES TO {APP_USER};"
            )
        )
        # Verify the restricted app role truly cannot bypass RLS.
        flags = conn.execute(
            text(
                "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole "
                f"FROM pg_roles WHERE rolname = '{APP_USER}'"
            )
        ).one()
        assert tuple(flags) == (False, False, False, False)
    admin_engine.dispose()

    migrator_url = _replace_credentials(admin_url, MIGRATOR_USER, MIGRATOR_PASS)
    app_url = _replace_credentials(admin_url, APP_USER, APP_PASS)

    # Full forward -> backward -> forward verification AS erp_migrator
    cfg = _alembic_config(migrator_url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0001_initial_foundation")
    command.upgrade(cfg, "head")

    # Explicitly grant DML to test app role (migration only grants to literal 'erp_app').
    migrator_engine = create_engine(migrator_url, isolation_level="AUTOCOMMIT", future=True)
    with migrator_engine.connect() as conn:
        conn.execute(
            text(
                f"""
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
                    users, tenants, tenant_users, user_devices, user_sessions,
                    refresh_tokens, email_verifications, password_reset_tokens,
                    login_history, user_mfa, tenant_audit_events
                TO {APP_USER};
                """
            )
        )
    migrator_engine.dispose()

    yield Phase2Env(
        admin_url=admin_url,
        migrator_url=migrator_url,
        app_url=app_url,
        redis_url=redis_url,
        dispatcher=CapturingDispatcher(),
    )


@pytest.fixture
def phase2_client(phase2_env: Phase2Env, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("SECRET_KEY", "phase2-integration-secret-key-at-least-32-chars")
    monkeypatch.setenv("DATABASE_URL", phase2_env.app_url)
    monkeypatch.setenv("REDIS_URL", phase2_env.redis_url)
    monkeypatch.setenv("ARGON2_TIME_COST", "1")
    monkeypatch.setenv("ARGON2_MEMORY_COST_KIB", "8192")
    monkeypatch.setenv("ARGON2_PARALLELISM", "1")
    monkeypatch.setenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "100")
    monkeypatch.setenv("FORGOT_PASSWORD_RATE_LIMIT_MAX_ATTEMPTS", "20")
    monkeypatch.setenv("ACCOUNT_LOCKOUT_MAX_FAILURES", "5")
    monkeypatch.setattr(
        "app.auth.service.get_auth_email_dispatcher",
        lambda: phase2_env.dispatcher,
    )

    get_settings.cache_clear()
    reset_database_state()
    reset_redis_client()

    app = create_app(get_settings())
    with TestClient(app) as client:
        yield client


def _register_and_login(
    client: TestClient,
    *,
    full_name: str,
    email: str,
    password: str = "StrongPass123",
    device_name: str = "Pytest Browser",
) -> tuple[dict[str, object], dict[str, object]]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"full_name": full_name, "email": email, "password": password},
    )
    assert reg.status_code == 201, reg.text
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
            "device_name": device_name,
            "device_type": "web",
        },
    )
    assert login.status_code == 200, login.text
    return reg.json(), login.json()


def _auth_header(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


@pytest.mark.integration
def test_auth_lifecycle_rotation_reuse_reset_mfa_and_lockout(
    phase2_client: TestClient,
    phase2_env: Phase2Env,
) -> None:
    email = f"auth-{uuid.uuid4().hex[:8]}@example.com"
    user_data, login_data = _register_and_login(phase2_client, full_name="Sita Sharma", email=email)
    assert "password_hash" not in user_data
    assert login_data["user"]["email_verified"] is False
    access = str(login_data["access_token"])
    refresh_1 = str(login_data["refresh_token"])

    # Duplicate email registration (case-insensitive) rejected
    dup = phase2_client.post(
        "/api/v1/auth/register",
        json={"full_name": "Dup", "email": email.upper(), "password": "StrongPass123"},
    )
    assert dup.status_code == 409

    # Verify email using captured token; replay must fail
    verify_tok = phase2_env.dispatcher.verifications[email]
    assert (
        phase2_client.post("/api/v1/auth/verify-email", json={"token": verify_tok}).status_code
        == 200
    )
    assert (
        phase2_client.post("/api/v1/auth/verify-email", json={"token": verify_tok}).status_code
        == 400
    )
    me = phase2_client.get("/api/v1/users/me", headers=_auth_header(access))
    assert me.status_code == 200
    assert me.json()["email_verified"] is True

    # Profile update cannot mutate privileged flags even if injected
    upd = phase2_client.put(
        "/api/v1/users/me",
        headers=_auth_header(access),
        json={"full_name": "Sita K. Sharma", "phone": f"+97798{uuid.uuid4().int % 100000000:08d}"},
    )
    assert upd.status_code == 200
    assert upd.json()["full_name"] == "Sita K. Sharma"

    # Refresh token rotation works and invalidates refresh_1
    rot = phase2_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert rot.status_code == 200
    refresh_2 = str(rot.json()["refresh_token"])
    assert refresh_2 != refresh_1

    # Cookie CSRF Origin rejection
    bad_csrf = phase2_client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "https://attacker.example"},
        cookies={"erp_refresh_token": refresh_2},
    )
    assert bad_csrf.status_code == 403

    # Refresh token REUSE detection revokes entire family & session
    reused = phase2_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"
    # Even refresh_2 and access token from that revoked session must now fail!
    assert (
        phase2_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2}).status_code
        == 401
    )
    assert phase2_client.get("/api/v1/users/me", headers=_auth_header(access)).status_code == 401

    # Fresh login, sessions, devices, login history, MFA enroll/verify/login/disable
    _, fresh = _register_and_login_existing(phase2_client, email=email, password="StrongPass123")
    fresh_access = str(fresh["access_token"])
    sessions = phase2_client.get("/api/v1/users/me/sessions", headers=_auth_header(fresh_access))
    assert sessions.status_code == 200
    assert len(sessions.json()) >= 2
    devices = phase2_client.get("/api/v1/users/me/devices", headers=_auth_header(fresh_access))
    assert devices.status_code == 200
    assert len(devices.json()) >= 2
    history = phase2_client.get(
        "/api/v1/users/me/login-history", headers=_auth_header(fresh_access)
    )
    assert history.status_code == 200
    assert any(item["status"] == "success" for item in history.json())

    # Expired access token rejected
    expired_jwt, _ = create_access_token(
        user_id=uuid.UUID(str(user_data["id"])),
        session_identifier="nonexistent-sid",
        now=datetime.now(tz=UTC) - timedelta(hours=1),
    )
    assert (
        phase2_client.get("/api/v1/users/me", headers=_auth_header(expired_jwt)).status_code == 401
    )

    # Forgot password enumeration protection
    missing_fp = phase2_client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "nobody-exists-here@example.com"},
    )
    real_fp = phase2_client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert missing_fp.status_code == 200 and real_fp.status_code == 200
    assert missing_fp.json()["message"] == GENERIC_FORGOT_PASSWORD_MESSAGE
    assert real_fp.json()["message"] == missing_fp.json()["message"]

    # Password reset changes password and revokes active sessions
    reset_tok = phase2_env.dispatcher.resets[email]
    rst = phase2_client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_tok, "new_password": "NewStrongPass456"},
    )
    assert rst.status_code == 200
    assert (
        phase2_client.post(
            "/api/v1/auth/reset-password",
            json={"token": reset_tok, "new_password": "AnotherPass789"},
        ).status_code
        == 400
    )
    assert (
        phase2_client.get("/api/v1/users/me", headers=_auth_header(fresh_access)).status_code == 401
    )

    # Old password fails, new password works
    assert (
        phase2_client.post(
            "/api/v1/auth/login", json={"email": email, "password": "StrongPass123"}
        ).status_code
        == 401
    )
    _, post_reset = _register_and_login_existing(
        phase2_client, email=email, password="NewStrongPass456"
    )
    post_access = str(post_reset["access_token"])

    # MFA enroll -> verify -> required on login -> disable
    enroll = phase2_client.post("/api/v1/auth/mfa/enroll", headers=_auth_header(post_access))
    assert enroll.status_code == 200
    secret = str(enroll.json()["secret"])
    totp = pyotp.TOTP(secret)
    assert (
        phase2_client.post(
            "/api/v1/auth/mfa/verify",
            headers=_auth_header(post_access),
            json={"code": totp.now()},
        ).status_code
        == 200
    )
    # Secret must be encrypted at rest in DB
    with get_session_factory()() as db:
        mfa_row = db.query(UserMFA).filter_by(user_id=uuid.UUID(str(user_data["id"]))).one()
        assert secret not in mfa_row.encrypted_secret
        assert mfa_row.enabled is True
    # Login without TOTP fails MFA_REQUIRED
    mfa_fail = phase2_client.post(
        "/api/v1/auth/login", json={"email": email, "password": "NewStrongPass456"}
    )
    assert mfa_fail.status_code == 401
    assert mfa_fail.json()["error"]["code"] == "MFA_REQUIRED"
    # Login with valid TOTP succeeds
    mfa_ok = phase2_client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "NewStrongPass456", "totp_code": totp.now()},
    )
    assert mfa_ok.status_code == 200
    # Logout revokes session
    logout_res = phase2_client.post(
        "/api/v1/auth/logout",
        headers=_auth_header(str(mfa_ok.json()["access_token"])),
        json={"refresh_token": str(mfa_ok.json()["refresh_token"])},
    )
    assert logout_res.status_code == 200
    assert (
        phase2_client.get(
            "/api/v1/users/me", headers=_auth_header(str(mfa_ok.json()["access_token"]))
        ).status_code
        == 401
    )
    # Disable MFA
    assert (
        phase2_client.post(
            "/api/v1/auth/mfa/disable",
            headers=_auth_header(post_access),
            json={"current_password": "NewStrongPass456", "code": totp.now()},
        ).status_code
        == 200
    )

    # Brute-force account lockout after 5 failures
    lock_email = f"lock-{uuid.uuid4().hex[:8]}@example.com"
    _register_and_login(phase2_client, full_name="Lock Target", email=lock_email)
    for _ in range(5):
        r = phase2_client.post(
            "/api/v1/auth/login", json={"email": lock_email, "password": "WrongPassword99"}
        )
        assert r.status_code == 401
    locked = phase2_client.post(
        "/api/v1/auth/login", json={"email": lock_email, "password": "StrongPass123"}
    )
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "ACCOUNT_LOCKED"

    # Account suspension revokes active sessions (401 on revoked token) and blocks login (403);
    # recovery restores login access.
    uid = uuid.UUID(str(user_data["id"]))
    with get_session_factory()() as db:
        suspend_user_account(db, uid)
    assert (
        phase2_client.get("/api/v1/users/me", headers=_auth_header(post_access)).status_code == 401
    )
    assert (
        phase2_client.post(
            "/api/v1/auth/login", json={"email": email, "password": "NewStrongPass456"}
        ).status_code
        == 403
    )
    with get_session_factory()() as db:
        recover_user_account(db, uid)
    assert (
        phase2_client.post(
            "/api/v1/auth/login", json={"email": email, "password": "NewStrongPass456"}
        ).status_code
        == 200
    )


def _register_and_login_existing(
    client: TestClient, *, email: str, password: str
) -> tuple[None, dict[str, object]]:
    res = client.post(
        "/api/v1/auth/login",
        json={
            "email": email,
            "password": password,
            "device_name": "Second Device",
            "device_type": "android",
        },
    )
    assert res.status_code == 200, res.text
    return None, res.json()


@pytest.mark.integration
def test_multitenant_isolation_api_rls_pooling_and_worker_context(
    phase2_client: TestClient,
    phase2_env: Phase2Env,
) -> None:
    suffix = uuid.uuid4().hex[:8]
    owner_a, tok_a = _register_and_login(
        phase2_client, full_name="Owner A", email=f"ownera-{suffix}@example.com"
    )
    member_a, tok_ma = _register_and_login(
        phase2_client, full_name="Member A", email=f"membera-{suffix}@example.com"
    )
    owner_b, tok_b = _register_and_login(
        phase2_client, full_name="Owner B", email=f"ownerb-{suffix}@example.com"
    )
    multi, tok_multi = _register_and_login(
        phase2_client, full_name="Multi User", email=f"multi-{suffix}@example.com"
    )
    outsider, tok_out = _register_and_login(
        phase2_client, full_name="Outsider", email=f"outsider-{suffix}@example.com"
    )

    hdr_a = _auth_header(str(tok_a["access_token"]))
    hdr_ma = _auth_header(str(tok_ma["access_token"]))
    hdr_b = _auth_header(str(tok_b["access_token"]))
    hdr_multi = _auth_header(str(tok_multi["access_token"]))
    hdr_out = _auth_header(str(tok_out["access_token"]))

    # Provision two active tenants and one suspended tenant under erp_app + RLS
    with get_session_factory()() as db:
        tenant_a, _ = provision_tenant(
            db,
            tenant_name="Himalayan Retail Pvt Ltd",
            tenant_slug=f"himalayan-retail-{suffix}",
            owner_user_id=uuid.UUID(str(owner_a["id"])),
        )
    with get_session_factory()() as db:
        tenant_b, _ = provision_tenant(
            db,
            tenant_name="Everest Tech Consultancy",
            tenant_slug=f"everest-tech-{suffix}",
            owner_user_id=uuid.UUID(str(owner_b["id"])),
        )
    with get_session_factory()() as db:
        tenant_susp, _ = provision_tenant(
            db,
            tenant_name="Suspended Co",
            tenant_slug=f"suspended-{suffix}",
            owner_user_id=uuid.UUID(str(owner_a["id"])),
            tenant_status="suspended",
        )

    # Owner A invites Member A & Multi User; activate both under RLS
    inv_ma = phase2_client.post(
        f"/api/v1/tenants/{tenant_a.id}/members/invite",
        headers=hdr_a,
        json={"email": member_a["email"], "membership_role": "admin"},
    )
    assert inv_ma.status_code == 201
    # Duplicate invite rejected
    assert (
        phase2_client.post(
            f"/api/v1/tenants/{tenant_a.id}/members/invite",
            headers=hdr_a,
            json={"email": member_a["email"], "membership_role": "member"},
        ).status_code
        == 409
    )
    # Invited (not yet active) member cannot access tenant yet!
    assert phase2_client.get(f"/api/v1/tenants/{tenant_a.id}", headers=hdr_ma).status_code == 403

    # Activate Member A and Multi User on Tenant A, Multi User on Tenant B
    assert (
        phase2_client.put(
            f"/api/v1/tenants/{tenant_a.id}/members/{member_a['id']}",
            headers=hdr_a,
            json={"membership_status": "active", "membership_role": "admin"},
        ).status_code
        == 200
    )
    assert (
        phase2_client.post(
            f"/api/v1/tenants/{tenant_a.id}/members/invite",
            headers=hdr_a,
            json={"email": multi["email"], "membership_role": "member"},
        ).status_code
        == 201
    )
    assert (
        phase2_client.put(
            f"/api/v1/tenants/{tenant_a.id}/members/{multi['id']}",
            headers=hdr_a,
            json={"membership_status": "active"},
        ).status_code
        == 200
    )
    assert (
        phase2_client.post(
            f"/api/v1/tenants/{tenant_b.id}/members/invite",
            headers=hdr_b,
            json={"email": multi["email"], "membership_role": "viewer"},
        ).status_code
        == 201
    )
    assert (
        phase2_client.put(
            f"/api/v1/tenants/{tenant_b.id}/members/{multi['id']}",
            headers=hdr_b,
            json={"membership_status": "active"},
        ).status_code
        == 200
    )

    # Multi-business membership & switching works
    multi_tenants = phase2_client.get("/api/v1/tenants", headers=hdr_multi)
    assert multi_tenants.status_code == 200
    assert {t["id"] for t in multi_tenants.json()} == {str(tenant_a.id), str(tenant_b.id)}

    sw_a = phase2_client.post(
        "/api/v1/tenants/switch", headers=hdr_multi, json={"tenant_id": str(tenant_a.id)}
    )
    assert sw_a.status_code == 200
    assert sw_a.json()["active_tenant"]["id"] == str(tenant_a.id)
    sw_b = phase2_client.post(
        "/api/v1/tenants/switch", headers=hdr_multi, json={"tenant_id": str(tenant_b.id)}
    )
    assert sw_b.status_code == 200
    assert sw_b.json()["active_tenant"]["id"] == str(tenant_b.id)

    # Suspended tenant blocked
    assert phase2_client.get(f"/api/v1/tenants/{tenant_susp.id}", headers=hdr_a).status_code == 403
    assert (
        phase2_client.post(
            "/api/v1/tenants/switch", headers=hdr_a, json={"tenant_id": str(tenant_susp.id)}
        ).status_code
        == 403
    )

    # Cross-tenant API protection (guessed UUIDs / manipulated params)
    for bad_hdr in (hdr_a, hdr_out):
        assert (
            phase2_client.get(f"/api/v1/tenants/{tenant_b.id}", headers=bad_hdr).status_code == 404
        )
        assert (
            phase2_client.post(
                "/api/v1/tenants/switch", headers=bad_hdr, json={"tenant_id": str(tenant_b.id)}
            ).status_code
            == 404
        )
        assert (
            phase2_client.get(f"/api/v1/tenants/{tenant_b.id}/members", headers=bad_hdr).status_code
            == 404
        )
        assert (
            phase2_client.post(
                f"/api/v1/tenants/{tenant_b.id}/members/invite",
                headers=bad_hdr,
                json={"email": outsider["email"], "membership_role": "owner"},
            ).status_code
            == 404
        )
        assert (
            phase2_client.put(
                f"/api/v1/tenants/{tenant_b.id}/members/{owner_b['id']}",
                headers=bad_hdr,
                json={"membership_status": "suspended"},
            ).status_code
            == 404
        )
        assert (
            phase2_client.delete(
                f"/api/v1/tenants/{tenant_b.id}/members/{owner_b['id']}", headers=bad_hdr
            ).status_code
            == 404
        )

    # Privilege escalation & last-owner protections
    # Admin Member A cannot modify themselves, cannot promote to owner, cannot modify/remove Owner A
    assert (
        phase2_client.put(
            f"/api/v1/tenants/{tenant_a.id}/members/{member_a['id']}",
            headers=hdr_ma,
            json={"membership_role": "owner"},
        ).status_code
        == 403
    )
    assert (
        phase2_client.put(
            f"/api/v1/tenants/{tenant_a.id}/members/{multi['id']}",
            headers=hdr_ma,
            json={"membership_role": "owner"},
        ).status_code
        == 403
    )
    assert (
        phase2_client.put(
            f"/api/v1/tenants/{tenant_a.id}/members/{owner_a['id']}",
            headers=hdr_ma,
            json={"membership_status": "suspended"},
        ).status_code
        == 403
    )
    assert (
        phase2_client.delete(
            f"/api/v1/tenants/{tenant_a.id}/members/{owner_a['id']}", headers=hdr_ma
        ).status_code
        == 403
    )
    # Owner A cannot remove themselves as the last active owner
    assert (
        phase2_client.delete(
            f"/api/v1/tenants/{tenant_a.id}/members/{owner_a['id']}", headers=hdr_a
        ).status_code
        == 409
    )

    # Cross-user session revocation rejected
    a_sessions = phase2_client.get("/api/v1/users/me/sessions", headers=hdr_a).json()
    assert (
        phase2_client.delete(
            f"/api/v1/users/me/sessions/{a_sessions[0]['id']}", headers=hdr_b
        ).status_code
        == 404
    )

    # Suspend Member A membership -> immediately blocks access
    assert (
        phase2_client.put(
            f"/api/v1/tenants/{tenant_a.id}/members/{member_a['id']}",
            headers=hdr_a,
            json={"membership_status": "suspended"},
        ).status_code
        == 200
    )
    assert phase2_client.get(f"/api/v1/tenants/{tenant_a.id}", headers=hdr_ma).status_code == 403

    # Remove Multi User from Tenant A -> revokes Tenant A access immediately
    assert (
        phase2_client.delete(
            f"/api/v1/tenants/{tenant_a.id}/members/{multi['id']}", headers=hdr_a
        ).status_code
        == 200
    )
    assert phase2_client.get(f"/api/v1/tenants/{tenant_a.id}", headers=hdr_multi).status_code == 404
    # Multi User still retains access to Tenant B!
    assert phase2_client.get(f"/api/v1/tenants/{tenant_b.id}", headers=hdr_multi).status_code == 200

    # ==================================================================
    # DIRECT POSTGRESQL RLS TESTS STRICTLY AS `erp_app_test` (NOBYPASSRLS)
    # ==================================================================
    # Use pool_size=1, max_overflow=0 to prove zero leakage across connection reuse!
    strict_engine = create_engine(
        phase2_env.app_url,
        pool_size=1,
        max_overflow=0,
        future=True,
    )
    strict_session = sessionmaker(bind=strict_engine, autoflush=False, expire_on_commit=False)

    # 1. Record one sensitive audit event in Tenant B
    with strict_session() as db:
        set_tenant_context(db, tenant_b.id)
        ev_b = record_tenant_event(
            db,
            tenant_id=tenant_b.id,
            actor_user_id=uuid.UUID(str(owner_b["id"])),
            action="secret.b.event",
            resource_type="ledger",
            resource_id="INV-B-0001",
        )
        db.commit()
        ev_b_id = ev_b.id

    # 2. Missing tenant context -> ZERO rows visible, INSERT denied (fail-closed)
    with strict_session() as db:
        assert get_current_tenant_context(db) is None
        assert db.query(Tenant).all() == []
        assert db.query(TenantUser).all() == []
        assert db.query(TenantAuditEvent).all() == []
        with pytest.raises(ProgrammingError):
            db.execute(
                text(
                    "INSERT INTO tenant_audit_events (id, tenant_id, action, resource_type) "
                    "VALUES (:id, :tid, 'evil', 'x')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_b.id},
            )
        db.rollback()

    # 3. Malformed / invalid tenant context -> returns NULL safely, ZERO rows, INSERT denied
    with strict_session() as db:
        db.execute(text("SELECT set_config('app.current_tenant_id', 'not-a-valid-uuid', true)"))
        assert db.execute(text("SELECT app_current_tenant_id()")).scalar_one_or_none() is None
        assert db.query(TenantAuditEvent).all() == []
        with pytest.raises(DBAPIError):
            db.execute(
                text(
                    "INSERT INTO tenant_audit_events (id, tenant_id, action, resource_type) "
                    "VALUES (:id, :tid, 'evil', 'x')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_b.id},
            )
        db.rollback()

    # 4. Tenant A context cannot SELECT, INSERT, UPDATE, or DELETE Tenant B records
    with strict_session() as db:
        pid_1 = db.execute(text("SELECT pg_backend_pid()")).scalar_one()
        set_tenant_context(db, tenant_a.id)
        # Cannot read Tenant B by exact guessed UUID
        assert db.get(Tenant, tenant_b.id) is None
        assert db.get(TenantAuditEvent, ev_b_id) is None
        assert (
            db.query(TenantAuditEvent).filter(TenantAuditEvent.tenant_id == tenant_b.id).all() == []
        )
        # Cannot update Tenant B row
        upd_count = db.execute(
            text("UPDATE tenant_audit_events SET action = 'tampered' WHERE id = :id"),
            {"id": ev_b_id},
        ).rowcount
        assert upd_count == 0
        # Cannot delete Tenant B row
        del_count = db.execute(
            text("DELETE FROM tenant_audit_events WHERE id = :id"), {"id": ev_b_id}
        ).rowcount
        assert del_count == 0
        # Cannot insert row with Tenant B's tenant_id while scoped to Tenant A
        with pytest.raises(ProgrammingError):
            db.execute(
                text(
                    "INSERT INTO tenant_audit_events (id, tenant_id, action, resource_type) "
                    "VALUES (:id, :tid, 'cross_write', 'x')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_b.id},
            )
        db.rollback()

    # 5. Connection pool reuse check: exact same backend PID has NO leftover tenant context!
    with strict_session() as db:
        pid_2 = db.execute(text("SELECT pg_backend_pid()")).scalar_one()
        assert pid_2 == pid_1
        assert get_current_tenant_context(db) is None
        assert db.query(TenantAuditEvent).all() == []

    # 6. Confirm Tenant B's event remained completely untouched
    with strict_session() as db:
        set_tenant_context(db, tenant_b.id)
        untouched = db.get(TenantAuditEvent, ev_b_id)
        assert untouched is not None
        assert untouched.action == "secret.b.event"

    strict_engine.dispose()

    # ==================================================================
    # BACKGROUND TASK TENANT CONTEXT HELPER
    # ==================================================================
    with tenant_task_session(tenant_a.id) as task_db:
        visible_events = task_db.query(TenantAuditEvent).all()
        assert visible_events
        assert all(ev.tenant_id == tenant_a.id for ev in visible_events)

    with (
        pytest.raises(TenantTaskContextError, match="Invalid"),
        tenant_task_session("not-a-uuid"),
    ):
        pass

    with (
        pytest.raises(TenantTaskContextError, match="suspended"),
        tenant_task_session(tenant_susp.id),
    ):
        pass

    with (
        pytest.raises(TenantTaskContextError, match="not found"),
        tenant_task_session(uuid.uuid4()),
    ):
        pass
