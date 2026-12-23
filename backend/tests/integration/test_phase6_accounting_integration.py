"""Phase 6 PostgreSQL integration tests: accounting invariants, immutability, AR/AP, tax & RLS."""

from __future__ import annotations

import io
import os
import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, text

from app.auth.models import User
from app.business.verification_service import (
    approve_and_activate_application,
    approve_document_admin,
)
from app.core.config import get_settings
from app.database.redis import reset_redis_client
from app.database.session import get_session_factory, reset_database_state
from app.database.tenant_context import set_tenant_context
from app.invoicing.service import next_invoice_number
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[2]
MIGRATOR_USER = "erp_migrator"
MIGRATOR_PASS = "migrator_p6_pw_only_123"
APP_USER = "erp_app"
APP_PASS = "app_p6_pw_only_123"


def _seed_id(key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_DNS, f"universal-erp.seed.{key}")


class _InMemoryStorage:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.objects: dict[str, tuple[bytes, str]] = {}

    def put_object(self, *, key: str, data: bytes, content_type: str) -> None:
        with self._lock:
            self.objects[key] = (data, content_type)

    def get_object(self, *, key: str) -> bytes:
        with self._lock:
            return self.objects[key][0]

    def delete_object(self, *, key: str) -> None:
        with self._lock:
            self.objects.pop(key, None)

    def generate_presigned_get_url(self, *, key: str, expires_in: int) -> str | None:
        del key, expires_in
        return None


def _make_png() -> bytes:
    img = Image.new("RGBA", (128, 128), (22, 101, 192, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_pdf_stub() -> bytes:
    return b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"


def _normalize_url(raw_url: str) -> str:
    if raw_url.startswith("postgresql+psycopg2://"):
        return raw_url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    if raw_url.startswith("postgresql://"):
        return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_url


def _with_credentials(url: str, username: str, password: str) -> str:
    p = urlparse(url)
    host = f"{p.hostname}:{p.port}" if p.port else str(p.hostname)
    return urlunparse((p.scheme, f"{username}:{password}@{host}", p.path, "", "", ""))


@dataclass
class Phase6Env:
    client: TestClient
    admin_url: str
    migrator_url: str
    app_url: str
    admin_uid: uuid.UUID
    storage: _InMemoryStorage


@pytest.fixture(scope="module")
def p6_env() -> Generator[Phase6Env]:
    os.environ["ENVIRONMENT"] = "test"
    os.environ["SECRET_KEY"] = "phase6-test-secret-key-minimum-32-chars-ok"
    os.environ["LOG_JSON"] = "false"
    os.environ["CSRF_PROTECT_COOKIES"] = "false"

    storage = _InMemoryStorage()
    pg = rd = None
    try:
        from testcontainers.postgres import PostgresContainer
        from testcontainers.redis import RedisContainer

        pg = PostgresContainer("postgres:17-alpine")
        pg.start()
        rd = RedisContainer("redis:7-alpine")
        rd.start()
        admin_url = _normalize_url(pg.get_connection_url())
        redis_url = f"redis://{rd.get_container_host_ip()}:{rd.get_exposed_port(6379)}/0"

        admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with admin_engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS citext;"))
            conn.execute(
                text(
                    f"""
                    DO $$
                    BEGIN
                        IF NOT EXISTS (
                            SELECT 1 FROM pg_roles WHERE rolname = '{MIGRATOR_USER}'
                        ) THEN
                            CREATE ROLE {MIGRATOR_USER} LOGIN PASSWORD '{MIGRATOR_PASS}'
                                NOSUPERUSER NOBYPASSRLS CREATEDB;
                        END IF;
                        IF NOT EXISTS (
                            SELECT 1 FROM pg_roles WHERE rolname = '{APP_USER}'
                        ) THEN
                            CREATE ROLE {APP_USER} LOGIN PASSWORD '{APP_PASS}'
                                NOSUPERUSER NOBYPASSRLS;
                        END IF;
                    END
                    $$;
                    GRANT ALL PRIVILEGES ON SCHEMA public TO {MIGRATOR_USER};
                    GRANT USAGE ON SCHEMA public TO {APP_USER};
                    """
                )
            )
        admin_engine.dispose()

        migrator_url = _with_credentials(admin_url, MIGRATOR_USER, MIGRATOR_PASS)
        app_url = _with_credentials(admin_url, APP_USER, APP_PASS)
        os.environ["MIGRATION_DATABASE_URL"] = migrator_url
        os.environ["DATABASE_URL"] = app_url
        os.environ["REDIS_URL"] = redis_url

        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
        cfg.set_main_option("sqlalchemy.url", migrator_url)
        command.upgrade(cfg, "head")

        reset_database_state()
        reset_redis_client()
        get_settings.cache_clear()

        import app.business.branding_service as bs_mod
        import app.business.service as svc_mod
        import app.business.verification_service as ver_mod
        import app.core.pdf_engine as pdf_mod

        svc_mod.get_object_storage = lambda: storage  # type: ignore[assignment]
        bs_mod.get_object_storage = lambda: storage  # type: ignore[assignment]
        ver_mod.get_object_storage = lambda: storage  # type: ignore[assignment]
        pdf_mod.get_object_storage = lambda: storage  # type: ignore[assignment]

        app = create_app(get_settings())
        with TestClient(app) as client:
            # Create a separate platform admin user (segregation of duties forbids self-approval)
            adm_pw = "AdminStrongPassword!123"
            adm_email = "p6_admin@example.com"
            r_adm = client.post(
                "/api/v1/auth/register",
                json={"email": adm_email, "full_name": "P6 Admin", "password": adm_pw},
            )
            assert r_adm.status_code == 201, r_adm.text
            adm_uid = uuid.UUID(r_adm.json()["id"])
            eng = create_engine(admin_url)
            with eng.begin() as conn:
                conn.execute(
                    text("UPDATE users SET is_platform_admin = true WHERE id = :u"),
                    {"u": adm_uid},
                )
            eng.dispose()
            yield Phase6Env(
                client=client,
                admin_url=admin_url,
                migrator_url=migrator_url,
                app_url=app_url,
                admin_uid=adm_uid,
                storage=storage,
            )
    finally:
        reset_database_state()
        reset_redis_client()
        get_settings.cache_clear()
        if rd is not None:
            rd.stop()
        if pg is not None:
            pg.stop()


def _register_and_activate(env: Phase6Env, email: str, name: str) -> tuple[str, uuid.UUID]:
    c = env.client
    pw = "StrongPassword!123"
    r = c.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": pw},
    )
    assert r.status_code == 201, r.text
    lg = c.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert lg.status_code == 200, lg.text
    token = lg.json()["access_token"]
    hdr = {"Authorization": f"Bearer {token}"}

    np_id = str(_seed_id("country.NP"))
    ind_id = str(_seed_id("industry.retail_wholesale"))
    cr = c.post(
        "/api/v1/onboarding/applications",
        headers=hdr,
        json={
            "legal_name": f"{name} Pvt Ltd",
            "business_type": "private_limited",
            "country_id": np_id,
            "primary_industry_id": ind_id,
        },
    )
    assert cr.status_code == 201, cr.text
    app_id = uuid.UUID(cr.json()["id"])
    tid = uuid.UUID(cr.json()["tenant_id"])

    upd = c.put(
        "/api/v1/onboarding/applications/me",
        headers=hdr,
        json={
            "current_step": 6,
            "business_information": {
                "legal_name": f"{name} Pvt Ltd",
                "business_type": "private_limited",
                "country_id": np_id,
                "primary_industry_id": ind_id,
                "industry_ids": [ind_id],
                "street_address": "New Road",
            },
            "tax_information": {
                "tax_identifier_type": "PAN",
                "pan_number": "609876543",
                "is_vat_registered": False,
            },
        },
    )
    assert upd.status_code == 200, upd.text
    assert (
        c.post(
            "/api/v1/onboarding/logo",
            headers=hdr,
            files={"file": ("logo.png", _make_png(), "image/png")},
        ).status_code
        == 201
    )
    for req in upd.json()["requirements"]:
        if req["is_required"]:
            assert (
                c.post(
                    "/api/v1/onboarding/documents",
                    headers=hdr,
                    data={"document_type": req["document_type"]},
                    files={"file": ("doc.pdf", _make_pdf_stub(), "application/pdf")},
                ).status_code
                == 201
            )
    sub = c.post("/api/v1/onboarding/applications/me/submit", headers=hdr)
    assert sub.status_code == 200, sub.text
    with get_session_factory()() as db:
        adm = db.get(User, env.admin_uid)
        assert adm is not None
        for d in sub.json()["documents"]:
            approve_document_admin(db, admin=adm, document_id=uuid.UUID(d["id"]))
        approve_and_activate_application(db, admin=adm, application_id=app_id, storage=env.storage)

    sw = c.post("/api/v1/tenants/switch", headers=hdr, json={"tenant_id": str(tid)})
    assert sw.status_code == 200, sw.text
    return sw.json()["access_token"], tid


@pytest.mark.integration
def test_phase6_accounting_invariants_and_isolation(p6_env: Phase6Env) -> None:
    c = p6_env.client
    tok_a, tid_a = _register_and_activate(p6_env, "p6_a@example.com", "Tenant A")
    tok_b, _tid_b = _register_and_activate(p6_env, "p6_b@example.com", "Tenant B")
    ha = {"Authorization": f"Bearer {tok_a}"}
    hb = {"Authorization": f"Bearer {tok_b}"}

    # 1. Seed & verify Chart of Accounts template
    seed = c.post(
        "/api/v1/accounting/accounts/seed-template",
        headers=ha,
        json={"template": "standard"},
    )
    assert seed.status_code == 200, seed.text
    accs = c.get("/api/v1/accounting/accounts", headers=ha)
    assert accs.status_code == 200, accs.text
    by_code = {a["code"]: a["id"] for a in accs.json()}
    assert "1000" in by_code and "4000" in by_code and "2110" in by_code

    # 2. Unbalanced journal MUST be rejected
    bad = c.post(
        "/api/v1/accounting/journals",
        headers=ha,
        json={
            "description": "Unbalanced test",
            "post_immediately": True,
            "lines": [
                {"account_id": by_code["1000"], "debit": "500", "credit": "0"},
                {"account_id": by_code["4000"], "debit": "0", "credit": "400"},
            ],
        },
    )
    assert bad.status_code == 400

    # 3. Balanced manual journal posts & is immutable (DB trigger blocks UPDATE/DELETE)
    good = c.post(
        "/api/v1/accounting/journals",
        headers=ha,
        json={
            "description": "Capital contribution",
            "post_immediately": True,
            "idempotency_key": "cap-001",
            "lines": [
                {"account_id": by_code["1000"], "debit": "10000", "credit": "0"},
                {"account_id": by_code["3000"], "debit": "0", "credit": "10000"},
            ],
        },
    )
    assert good.status_code == 201, good.text
    je_id = good.json()["id"]

    # Idempotency: posting same key returns same journal without duplicating
    dup = c.post(
        "/api/v1/accounting/journals",
        headers=ha,
        json={
            "description": "Capital contribution",
            "post_immediately": True,
            "idempotency_key": "cap-001",
            "lines": [
                {"account_id": by_code["1000"], "debit": "10000", "credit": "0"},
                {"account_id": by_code["3000"], "debit": "0", "credit": "10000"},
            ],
        },
    )
    assert dup.status_code == 201
    assert dup.json()["id"] == je_id

    # DB-level trigger blocks mutating or deleting posted journal
    eng = create_engine(p6_env.app_url)
    with eng.begin() as conn:
        conn.execute(
            text("SELECT set_config('app.current_tenant_id', :t, true)"), {"t": str(tid_a)}
        )
        with pytest.raises(Exception, match="immutable"):
            conn.execute(
                text("UPDATE journal_entries SET description = 'hacked' WHERE id = :id"),
                {"id": je_id},
            )
    eng.dispose()

    # 4. Reversal offsets original entry cleanly
    rev = c.post(f"/api/v1/accounting/journals/{je_id}/reverse", headers=ha, json={"reason": "fix"})
    assert rev.status_code == 200, rev.text
    assert rev.json()["reversal_of_id"] == je_id

    # 5. Seed Nepal default tax config, create customer, issue invoice + PDF
    assert c.get("/api/v1/tax/configuration", headers=ha).status_code == 200
    cust = c.post("/api/v1/customers", headers=ha, json={"full_name": "Kathmandu Mart"})
    assert cust.status_code == 201, cust.text
    cust_id = cust.json()["id"]

    inv = c.post(
        "/api/v1/invoices",
        headers=ha,
        json={
            "invoice_type": "tax_invoice",
            "customer_id": cust_id,
            "issue_immediately": True,
            "items": [{"description": "ERP Setup", "quantity": "1", "unit_price": "1000"}],
        },
    )
    assert inv.status_code == 201, inv.text
    assert Decimal(inv.json()["tax_total"]) == Decimal("130.0000")
    assert Decimal(inv.json()["grand_total"]) == Decimal("1130.0000")
    inv_id = inv.json()["id"]

    pdf_a4 = c.get(f"/api/v1/invoices/{inv_id}/pdf?paper_size=a4", headers=ha)
    assert pdf_a4.status_code == 200 and pdf_a4.content.startswith(b"%PDF")
    pdf_80 = c.get(f"/api/v1/invoices/{inv_id}/pdf?paper_size=thermal_80", headers=ha)
    assert pdf_80.status_code == 200 and pdf_80.content.startswith(b"%PDF")

    # Tenant B CANNOT read Tenant A's invoice or journals
    assert c.get(f"/api/v1/invoices/{inv_id}", headers=hb).status_code == 404
    assert c.get(f"/api/v1/accounting/journals/{je_id}", headers=hb).status_code == 404

    # 6. Financial statements balance
    tb = c.get("/api/v1/reports/trial-balance", headers=ha).json()
    assert tb["is_balanced"] is True
    bs = c.get("/api/v1/reports/balance-sheet", headers=ha).json()
    assert bs["is_balanced"] is True
    pnl = c.get("/api/v1/reports/profit-loss", headers=ha).json()
    assert Decimal(pnl["total_revenue"]) == Decimal("1000.0000")

    # 7. Concurrent invoice number generation yields zero duplicates
    sf = get_session_factory()
    results: list[str] = []
    lock = threading.Lock()

    def _gen() -> None:
        with sf() as s:
            set_tenant_context(s, tid_a)
            num = next_invoice_number(s, tenant_id=tid_a, prefix="CONC", fiscal_year="2083-84")
            s.commit()
            with lock:
                results.append(num)

    with ThreadPoolExecutor(max_workers=5) as ex:
        list(ex.map(lambda _: _gen(), range(10)))
    assert len(set(results)) == 10

    # 8. Closed period blocks unauthorized posting
    fy = c.post(
        "/api/v1/accounting/fiscal-years",
        headers=ha,
        json={
            "name": "FY-CLOSE-TEST",
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "is_current": False,
        },
    )
    assert fy.status_code == 201, fy.text
    fy_id = fy.json()["id"]
    closed = c.post(f"/api/v1/accounting/fiscal-years/{fy_id}/close", headers=ha, json={})
    assert closed.status_code == 200, closed.text

    blocked = c.post(
        "/api/v1/accounting/journals",
        headers=ha,
        json={
            "entry_date": date(2024, 6, 15).isoformat(),
            "description": "Should fail in closed FY",
            "post_immediately": True,
            "lines": [
                {"account_id": by_code["1000"], "debit": "50", "credit": "0"},
                {"account_id": by_code["3000"], "debit": "0", "credit": "50"},
            ],
        },
    )
    assert blocked.status_code == 409

    # 9. Fixed asset depreciation & tax report
    fa = c.post(
        "/api/v1/accounting/fixed-assets",
        headers=ha,
        json={
            "asset_code": "LAP-01",
            "name": "Dev Laptop",
            "acquisition_date": date.today().isoformat(),
            "acquisition_cost": "120000",
            "useful_life_months": 60,
        },
    )
    assert fa.status_code == 201, fa.text
    dep = c.post(
        f"/api/v1/accounting/fixed-assets/{fa.json()['id']}/depreciate", headers=ha, json={}
    )
    assert dep.status_code == 200
    assert Decimal(dep.json()["amount"]) == Decimal("2000.0000")

    tax_rep = c.get("/api/v1/tax/reports", headers=ha).json()
    assert Decimal(tax_rep["output_sales_tax"]) == Decimal("130.0000")

    # Trial balance MUST still balance after all operations!
    tb_final = c.get("/api/v1/reports/trial-balance", headers=ha).json()
    assert tb_final["is_balanced"] is True
