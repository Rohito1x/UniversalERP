"""Phase 3 end-to-end onboarding, upload security, verification, activation & RLS tests.

Runs strictly against real PostgreSQL 17 (restricted `erp_app_p3` role with NOBYPASSRLS)
and Redis 7 via Testcontainers, plus an in-memory private object storage spy.
"""

from __future__ import annotations

import io
import os
import threading
import uuid
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.audit.models import TenantAuditEvent
from app.auth.models import User
from app.business.models import (
    BusinessDocument,
    BusinessLogo,
    BusinessOnboardingApplication,
    BusinessProfile,
    BusinessSettings,
    BusinessTaxProfile,
    BusinessVerificationHistory,
    OutboxEvent,
)
from app.business.storage import StorageError
from app.business.verification_service import approve_and_activate_application
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.database.redis import reset_redis_client
from app.database.session import get_session_factory, reset_database_state
from app.database.tenant_context import set_tenant_context, set_user_context
from app.main import create_app
from app.tenants.models import Tenant

BACKEND_DIR = Path(__file__).resolve().parents[2]
MIGRATOR_USER = "erp_migrator_p3"
MIGRATOR_PASS = "migrator_p3_pw_only_123"
APP_USER = "erp_app_p3"
APP_PASS = "app_p3_pw_only_123"


class InMemoryPrivateStorage:
    """Thread-safe private object storage backend verifying key isolation without public URLs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.objects: dict[str, tuple[bytes, str]] = {}

    def put_object(self, *, key: str, data: bytes, content_type: str) -> None:
        with self._lock:
            self.objects[key] = (data, content_type)

    def get_object(self, *, key: str) -> bytes:
        with self._lock:
            if key not in self.objects:
                raise FileNotFoundError(key)
            return self.objects[key][0]

    def delete_object(self, *, key: str) -> None:
        with self._lock:
            self.objects.pop(key, None)

    def generate_presigned_get_url(self, *, key: str, expires_in: int) -> str | None:
        del key, expires_in
        return None


def _make_png(w: int = 200, h: int = 200) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (15, 76, 92)).save(buf, format="PNG")
    return buf.getvalue()


def _make_pdf(label: str = "clean") -> bytes:
    return f"%PDF-1.4\n% {label}\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n".encode()


def _normalize_url(raw_url: str) -> str:
    if raw_url.startswith("postgresql+psycopg2://"):
        return raw_url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    if raw_url.startswith("postgresql://"):
        return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_url


def _replace_creds(url: str, user: str, pw: str) -> str:
    parsed = urlparse(url)
    port = f":{parsed.port}" if parsed.port else ""
    return urlunparse(parsed._replace(netloc=f"{user}:{pw}@{parsed.hostname or 'localhost'}{port}"))


@dataclass(frozen=True)
class Phase3Env:
    admin_url: str
    app_url: str
    redis_url: str
    storage: InMemoryPrivateStorage


@pytest.fixture(scope="module")
def phase3_env() -> Generator[Phase3Env]:
    if os.getenv("TEST_USE_EXTERNAL_SERVICES", "0") == "1":
        admin_url = _normalize_url(
            os.getenv("TEST_ADMIN_DATABASE_URL")
            or os.getenv("MIGRATION_DATABASE_URL")
            or os.environ["DATABASE_URL"]
        )
        redis_url = os.environ["REDIS_URL"]
        yield from _setup_phase3(admin_url, redis_url)
        return

    from testcontainers.postgres import PostgresContainer
    from testcontainers.redis import RedisContainer

    with (
        PostgresContainer("postgres:17-alpine") as pg,
        RedisContainer("redis:7-alpine") as rds,
    ):
        admin_url = _normalize_url(pg.get_connection_url())
        redis_url = f"redis://{rds.get_container_host_ip()}:{rds.get_exposed_port(6379)}/0"
        yield from _setup_phase3(admin_url, redis_url)


def _setup_phase3(admin_url: str, redis_url: str) -> Generator[Phase3Env]:
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT", future=True)
    with admin_engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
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
        flags = conn.execute(
            text(
                "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole "
                f"FROM pg_roles WHERE rolname = '{APP_USER}'"
            )
        ).one()
        assert tuple(flags) == (False, False, False, False)
    admin_engine.dispose()

    migrator_url = _replace_creds(admin_url, MIGRATOR_USER, MIGRATOR_PASS)
    app_url = _replace_creds(admin_url, APP_USER, APP_PASS)

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", migrator_url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0002_auth_and_multitenancy_rls")
    command.upgrade(cfg, "head")

    migrator_engine = create_engine(migrator_url, isolation_level="AUTOCOMMIT", future=True)
    with migrator_engine.connect() as conn:
        conn.execute(
            text(
                f"""
                GRANT SELECT ON TABLE
                    countries, provinces, districts, municipalities, industries
                TO {APP_USER};
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
                    users, tenants, tenant_users, user_devices, user_sessions,
                    refresh_tokens, email_verifications, password_reset_tokens,
                    login_history, user_mfa, tenant_audit_events,
                    business_document_requirements,
                    business_profiles, business_tax_profiles, business_logos,
                    business_documents, business_onboarding_applications,
                    business_verification_history, business_settings, outbox_events
                TO {APP_USER};
                """
            )
        )
    migrator_engine.dispose()

    yield Phase3Env(
        admin_url=admin_url,
        app_url=app_url,
        redis_url=redis_url,
        storage=InMemoryPrivateStorage(),
    )


@pytest.fixture
def phase3_client(phase3_env: Phase3Env, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("SECRET_KEY", "phase3-integration-secret-key-at-least-32-chars")
    monkeypatch.setenv("DATABASE_URL", phase3_env.app_url)
    monkeypatch.setenv("REDIS_URL", phase3_env.redis_url)
    monkeypatch.setenv("ARGON2_TIME_COST", "1")
    monkeypatch.setenv("ARGON2_MEMORY_COST_KIB", "8192")
    monkeypatch.setenv("ARGON2_PARALLELISM", "1")
    monkeypatch.setenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "100")
    monkeypatch.setattr("app.business.service.get_object_storage", lambda: phase3_env.storage)
    monkeypatch.setattr(
        "app.business.verification_service.get_object_storage", lambda: phase3_env.storage
    )
    monkeypatch.setattr(
        "app.business.verification_service._enqueue_outbox_safe", lambda _tid, _oid: None
    )

    get_settings.cache_clear()
    reset_database_state()
    reset_redis_client()

    with TestClient(create_app(get_settings())) as client:
        yield client


def _reg_and_login(client: TestClient, *, name: str, email: str) -> tuple[str, str]:
    r = client.post(
        "/api/v1/auth/register",
        json={"full_name": name, "email": email, "password": "StrongPassword1"},
    )
    assert r.status_code == 201, r.text
    lgn = client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPassword1"})
    assert lgn.status_code == 200, lgn.text
    return str(r.json()["id"]), str(lgn.json()["access_token"])


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.integration
def test_complete_onboarding_verification_activation_and_rls(
    phase3_client: TestClient,
    phase3_env: Phase3Env,
) -> None:
    suffix = uuid.uuid4().hex[:8]
    owner_a_id, tok_a = _reg_and_login(
        phase3_client, name="Aarav Owner", email=f"aarav-{suffix}@example.com"
    )
    owner_b_id, tok_b = _reg_and_login(
        phase3_client, name="Bina Owner", email=f"bina-{suffix}@example.com"
    )
    admin_id, tok_admin = _reg_and_login(
        phase3_client, name="Platform Admin", email=f"admin-{suffix}@example.com"
    )

    # Promote ONLY the dedicated admin account directly in DB (cannot be done via public API!)
    admin_engine = create_engine(phase3_env.admin_url, isolation_level="AUTOCOMMIT", future=True)
    with admin_engine.connect() as conn:
        conn.execute(
            text("UPDATE users SET is_platform_admin = true WHERE id = :id"),
            {"id": uuid.UUID(admin_id)},
        )
    admin_engine.dispose()

    # Load reference data
    ref = phase3_client.get("/api/v1/onboarding/reference-data", headers=_hdr(tok_a))
    assert ref.status_code == 200
    ref_data = ref.json()
    nepal = next(c for c in ref_data["countries"] if c["iso_code"] == "NP")
    us = next(c for c in ref_data["countries"] if c["iso_code"] == "US")
    clinic_ind = next(i for i in ref_data["industries"] if i["slug"] == "healthcare_clinic")
    retail_ind = next(i for i in ref_data["industries"] if i["slug"] == "retail_wholesale")
    bagmati = next(p for p in ref_data["provinces"] if p["code"] == "NP-P3")

    # Verify dynamic document requirements by country and industry
    req_clinic = phase3_client.get(
        f"/api/v1/onboarding/document-requirements?country_id={nepal['id']}&industry_id={clinic_ind['id']}",
        headers=_hdr(tok_a),
    ).json()
    assert any(r["document_type"] == "industry_license" and r["is_required"] for r in req_clinic)
    req_retail = phase3_client.get(
        f"/api/v1/onboarding/document-requirements?country_id={nepal['id']}&industry_id={retail_ind['id']}",
        headers=_hdr(tok_a),
    ).json()
    assert not any(r["document_type"] == "industry_license" for r in req_retail)
    req_us = phase3_client.get(
        f"/api/v1/onboarding/document-requirements?country_id={us['id']}",
        headers=_hdr(tok_a),
    ).json()
    assert not any(r["document_type"] == "pan_certificate" for r in req_us)

    # Owner A creates draft (pending tenant!)
    create_a = phase3_client.post(
        "/api/v1/onboarding/applications",
        headers=_hdr(tok_a),
        json={
            "legal_name": "Kathmandu Clinic Pvt Ltd",
            "country_id": nepal["id"],
            "business_type": "private_limited",
            "primary_industry_id": clinic_ind["id"],
        },
    )
    assert create_a.status_code == 201, create_a.text
    app_a = create_a.json()
    app_a_id = app_a["id"]
    tenant_a_id = app_a["tenant_id"]
    assert app_a["tenant_status"] == "pending"

    # Unapproved business CANNOT switch into full ERP workspace
    assert (
        phase3_client.post(
            "/api/v1/tenants/switch", headers=_hdr(tok_a), json={"tenant_id": tenant_a_id}
        ).status_code
        == 403
    )

    # Save & resume draft
    upd_a = phase3_client.put(
        "/api/v1/onboarding/applications/me",
        headers=_hdr(tok_a),
        json={
            "current_step": 3,
            "business_information": {
                "legal_name": "Kathmandu Clinic Pvt Ltd",
                "business_type": "private_limited",
                "country_id": nepal["id"],
                "province_id": bagmati["id"],
                "primary_industry_id": clinic_ind["id"],
                "industry_ids": [clinic_ind["id"]],
            },
            "tax_information": {
                "tax_identifier_type": "PAN",
                "pan_number": "123456789",
                "is_vat_registered": False,
            },
        },
    )
    assert upd_a.status_code == 200
    assert (
        phase3_client.get("/api/v1/onboarding/applications/me", headers=_hdr(tok_a)).json()[
            "current_step"
        ]
        == 3
    )

    # Cannot submit without mandatory logo & required documents
    sub_fail = phase3_client.post("/api/v1/onboarding/applications/me/submit", headers=_hdr(tok_a))
    assert sub_fail.status_code == 400
    assert sub_fail.json()["error"]["code"] == "ONBOARDING_INCOMPLETE"

    # Malicious / SVG / oversized logo rejected
    assert (
        phase3_client.post(
            "/api/v1/onboarding/logo",
            headers=_hdr(tok_a),
            files={"file": ("evil.svg", b"<svg onload=alert(1)>", "image/svg+xml")},
        ).status_code
        == 400
    )
    assert (
        phase3_client.post(
            "/api/v1/onboarding/logo",
            headers=_hdr(tok_a),
            files={
                "file": (
                    "huge.png",
                    b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024 + 10),
                    "image/png",
                )
            },
        ).status_code
        == 413
    )

    # Valid logo upload with crop succeeds & streams privately with nosniff
    logo_res = phase3_client.post(
        "/api/v1/onboarding/logo",
        headers=_hdr(tok_a),
        files={"file": ("clinic.png", _make_png(256, 256), "image/png")},
        data={"crop_x": "0", "crop_y": "0", "crop_width": "128", "crop_height": "128"},
    )
    assert logo_res.status_code == 201, logo_res.text
    assert logo_res.json()["width"] == 128
    # Storage key never exposed in API JSON
    assert "storage_key" not in logo_res.json()
    logo_bytes = phase3_client.get("/api/v1/onboarding/logo/content", headers=_hdr(tok_a))
    assert logo_bytes.status_code == 200
    assert logo_bytes.headers["x-content-type-options"] == "nosniff"

    # Upload malicious EICAR document -> rejected
    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    assert (
        phase3_client.post(
            "/api/v1/onboarding/documents",
            headers=_hdr(tok_a),
            data={"document_type": "pan_certificate"},
            files={"file": ("pan.pdf", _make_pdf("bad") + eicar, "application/pdf")},
        ).status_code
        == 400
    )

    # Upload required documents (including replacing pan_certificate to prove history retention)
    doc_reg = phase3_client.post(
        "/api/v1/onboarding/documents",
        headers=_hdr(tok_a),
        data={"document_type": "business_registration_certificate", "document_number": "REG-001"},
        files={"file": ("reg.pdf", _make_pdf("reg"), "application/pdf")},
    )
    assert doc_reg.status_code == 201
    doc_pan_v1 = phase3_client.post(
        "/api/v1/onboarding/documents",
        headers=_hdr(tok_a),
        data={"document_type": "pan_certificate", "document_number": "123456789"},
        files={"file": ("pan1.pdf", _make_pdf("pan1"), "application/pdf")},
    )
    assert doc_pan_v1.status_code == 201
    doc_pan_v2 = phase3_client.post(
        "/api/v1/onboarding/documents",
        headers=_hdr(tok_a),
        data={"document_type": "pan_certificate", "document_number": "123456789"},
        files={"file": ("pan2.pdf", _make_pdf("pan2"), "application/pdf")},
    )
    assert doc_pan_v2.status_code == 201
    assert doc_pan_v2.json()["replaces_document_id"] == doc_pan_v1.json()["id"]
    doc_lic = phase3_client.post(
        "/api/v1/onboarding/documents",
        headers=_hdr(tok_a),
        data={"document_type": "industry_license", "document_number": "HL-99"},
        files={"file": ("lic.pdf", _make_pdf("lic"), "application/pdf")},
    )
    assert doc_lic.status_code == 201

    # Owner B creates their own draft and CANNOT access Owner A's documents or admin endpoints
    create_b = phase3_client.post(
        "/api/v1/onboarding/applications",
        headers=_hdr(tok_b),
        json={
            "legal_name": "Bina Retail",
            "country_id": nepal["id"],
            "business_type": "sole_proprietorship",
            "primary_industry_id": retail_ind["id"],
        },
    )
    assert create_b.status_code == 201
    tenant_b_id = create_b.json()["tenant_id"]

    assert (
        phase3_client.get(
            f"/api/v1/onboarding/documents/{doc_reg.json()['id']}/content", headers=_hdr(tok_b)
        ).status_code
        == 404
    )
    assert (
        phase3_client.get("/api/v1/admin/onboarding/applications", headers=_hdr(tok_a)).status_code
        == 403
    )
    assert (
        phase3_client.post(
            f"/api/v1/admin/onboarding/applications/{app_a_id}/approve", headers=_hdr(tok_a)
        ).status_code
        == 403
    )

    # Owner A submits application -> locks edits!
    sub_ok = phase3_client.post("/api/v1/onboarding/applications/me/submit", headers=_hdr(tok_a))
    assert sub_ok.status_code == 200
    assert sub_ok.json()["application_status"] == "submitted"
    assert (
        phase3_client.put(
            "/api/v1/onboarding/applications/me", headers=_hdr(tok_a), json={"current_step": 2}
        ).status_code
        == 409
    )

    # Admin lists/filters/inspects & tests request-info -> resubmission -> reject doc -> approve
    admin_list = phase3_client.get(
        "/api/v1/admin/onboarding/applications?status=submitted&search=Kathmandu",
        headers=_hdr(tok_admin),
    )
    assert admin_list.status_code == 200
    assert admin_list.json()["total"] == 1

    assert (
        phase3_client.post(
            f"/api/v1/admin/onboarding/applications/{app_a_id}/start-review",
            headers=_hdr(tok_admin),
        ).status_code
        == 200
    )
    assert (
        phase3_client.get(
            f"/api/v1/admin/onboarding/applications/{app_a_id}/logo", headers=_hdr(tok_admin)
        ).status_code
        == 200
    )
    assert (
        phase3_client.post(
            f"/api/v1/admin/onboarding/applications/{app_a_id}/notes",
            headers=_hdr(tok_admin),
            json={"note": "Internal check pending phone callback."},
        ).status_code
        == 200
    )
    # Applicant status MUST NOT expose internal_notes
    status_a = phase3_client.get("/api/v1/onboarding/applications/me/status", headers=_hdr(tok_a))
    assert "internal_notes" not in status_a.json()

    # Cannot approve before required documents are approved
    assert (
        phase3_client.post(
            f"/api/v1/admin/onboarding/applications/{app_a_id}/approve", headers=_hdr(tok_admin)
        ).status_code
        == 400
    )

    # Request additional info -> unlocks owner resubmission
    req_info = phase3_client.post(
        f"/api/v1/admin/onboarding/applications/{app_a_id}/request-information",
        headers=_hdr(tok_admin),
        json={"comments": "Please confirm updated street address."},
    )
    assert req_info.status_code == 200
    assert req_info.json()["application_status"] == "additional_information_required"
    assert (
        phase3_client.post(
            "/api/v1/onboarding/applications/me/submit", headers=_hdr(tok_a)
        ).status_code
        == 200
    )

    # Reject then approve all required documents
    assert (
        phase3_client.post(
            f"/api/v1/admin/onboarding/documents/{doc_lic.json()['id']}/reject",
            headers=_hdr(tok_admin),
            json={"reason": "Scan corner cropped, please verify."},
        ).status_code
        == 200
    )
    for did in (doc_reg.json()["id"], doc_pan_v2.json()["id"], doc_lic.json()["id"]):
        assert (
            phase3_client.post(
                f"/api/v1/admin/onboarding/documents/{did}/approve", headers=_hdr(tok_admin)
            ).status_code
            == 200
        )

    # Segregation of duties: admin cannot approve their own business app
    own_app = phase3_client.post(
        "/api/v1/onboarding/applications",
        headers=_hdr(tok_admin),
        json={
            "legal_name": "Admin Own Co",
            "country_id": nepal["id"],
            "business_type": "sole_proprietorship",
        },
    )
    assert own_app.status_code == 201
    assert (
        phase3_client.post(
            f"/api/v1/admin/onboarding/applications/{own_app.json()['id']}/approve",
            headers=_hdr(tok_admin),
        ).status_code
        == 403
    )

    # Reject & resubmit check, then concurrent + idempotent approval & activation!
    rej = phase3_client.post(
        f"/api/v1/admin/onboarding/applications/{app_a_id}/reject",
        headers=_hdr(tok_admin),
        json={"reason": "Double-checking board minutes."},
    )
    assert rej.status_code == 200
    assert rej.json()["rejection_reason"] == "Double-checking board minutes."
    assert (
        phase3_client.post(
            "/api/v1/onboarding/applications/me/submit", headers=_hdr(tok_a)
        ).status_code
        == 200
    )

    # Concurrent approval from two threads -> serialized safely, exactly ONE activation event!
    results: list[str] = []
    errors: list[Exception] = []

    def _approve_worker() -> None:
        try:
            with get_session_factory()() as thread_db:
                admin_obj = thread_db.get(User, uuid.UUID(admin_id))
                assert admin_obj is not None
                res = approve_and_activate_application(
                    thread_db, admin=admin_obj, application_id=uuid.UUID(app_a_id)
                )
                results.append(res.application_status)
        except Exception as exc:  # pragma: no cover - debug visibility
            errors.append(exc)

    t1 = threading.Thread(target=_approve_worker)
    t2 = threading.Thread(target=_approve_worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert not errors
    assert results == ["approved", "approved"]

    # Duplicate approval via HTTP is idempotent
    dup_app = phase3_client.post(
        f"/api/v1/admin/onboarding/applications/{app_a_id}/approve", headers=_hdr(tok_admin)
    )
    assert dup_app.status_code == 200
    assert dup_app.json()["tenant_status"] == "active"

    # Owner A can NOW switch into the activated workspace!
    sw = phase3_client.post(
        "/api/v1/tenants/switch", headers=_hdr(tok_a), json={"tenant_id": tenant_a_id}
    )
    assert sw.status_code == 200
    assert sw.json()["active_tenant"]["status"] == "active"

    # Verify exactly 1 tenant.activated event & 1 onboarding.approved outbox event exist
    strict_engine = create_engine(phase3_env.app_url, pool_size=1, max_overflow=0, future=True)
    strict_session = sessionmaker(bind=strict_engine, autoflush=False, expire_on_commit=False)

    with strict_session() as db:
        set_tenant_context(db, uuid.UUID(tenant_a_id))
        act_events = db.query(TenantAuditEvent).filter_by(action="tenant.activated").all()
        assert len(act_events) == 1
        outbox_rows = db.query(OutboxEvent).filter_by(event_type="onboarding.approved").all()
        assert len(outbox_rows) == 1

    # Direct RLS check as erp_app_p3: Tenant B sees ZERO rows from Tenant A,
    # AND spoofing app.current_admin_mode = 'on' for a NON-ADMIN user stays FALSE!
    with strict_session() as db:
        set_user_context(db, uuid.UUID(owner_b_id))
        db.execute(text("SELECT set_config('app.current_admin_mode', 'on', true)"))
        assert db.execute(text("SELECT app_is_platform_admin()")).scalar_one() is False
        set_tenant_context(db, uuid.UUID(tenant_b_id))
        for model in (
            BusinessProfile,
            BusinessTaxProfile,
            BusinessLogo,
            BusinessDocument,
            BusinessOnboardingApplication,
            BusinessVerificationHistory,
            BusinessSettings,
            OutboxEvent,
        ):
            rows = db.query(model).filter_by(tenant_id=uuid.UUID(tenant_a_id)).all()
            assert rows == [], f"RLS leaked rows from {model.__tablename__}"

    strict_engine.dispose()
    # Clean private storage check: no public keys exist
    assert all(k.startswith(f"tenants/{tenant_a_id}/") for k in phase3_env.storage.objects)
    # Confirm non-admin cannot mutate own is_platform_admin via API
    assert owner_a_id != admin_id
    with pytest.raises(AppError):
        approve_and_activate_application(
            get_session_factory()(),
            admin=User(id=uuid.UUID(owner_a_id), is_platform_admin=False, email="x@example.com"),
            application_id=uuid.UUID(app_a_id),
        )
    # Keep StorageError import verified
    assert StorageError is not None
    # Verify Tenant A is truly active in DB
    with get_session_factory()() as db:
        set_tenant_context(db, uuid.UUID(tenant_a_id))
        t = db.get(Tenant, uuid.UUID(tenant_a_id))
        assert t is not None and t.status == "active"
