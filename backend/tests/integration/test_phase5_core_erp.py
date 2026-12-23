"""Phase 5 end-to-end tests: core ERP workflows, FIFO/WAC, concurrency, PDFs, RBAC & FORCE RLS."""

from __future__ import annotations

import io
import os
import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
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
from app.core.exceptions import AppError
from app.database.redis import reset_redis_client
from app.database.session import get_session_factory, reset_database_state
from app.database.tenant_context import set_tenant_context
from app.inventory.models import Product
from app.inventory.service import record_stock_movement
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[2]
MIGRATOR_USER = "erp_migrator"
MIGRATOR_PASS = "migrator_p5_pw_only_123"
APP_USER = "erp_app"
APP_PASS = "app_p5_pw_only_123"


class InMemoryPrivateStorage:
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


def _make_png(rgb: tuple[int, int, int] = (29, 78, 216)) -> bytes:
    img = Image.new("RGBA", (120, 120), (*rgb, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_pdf_stub() -> bytes:
    return b"%PDF-1.4\n% clean\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"


def _normalize_url(raw_url: str) -> str:
    if raw_url.startswith("postgresql+psycopg2://"):
        return raw_url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    if raw_url.startswith("postgresql://"):
        return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return raw_url


def _replace_creds(url: str, user: str, pw: str) -> str:
    p = urlparse(url)
    port = f":{p.port}" if p.port else ""
    return urlunparse(p._replace(netloc=f"{user}:{pw}@{p.hostname or 'localhost'}{port}"))


def _seed_id(key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_DNS, f"universal-erp.seed.{key}")


@dataclass(frozen=True)
class Phase5Env:
    admin_url: str
    app_url: str
    redis_url: str
    storage: InMemoryPrivateStorage


@pytest.fixture(scope="module")
def phase5_env() -> Generator[Phase5Env]:
    if os.getenv("TEST_USE_EXTERNAL_SERVICES", "0") == "1":
        admin_url = _normalize_url(
            os.getenv("TEST_ADMIN_DATABASE_URL")
            or os.getenv("MIGRATION_DATABASE_URL")
            or os.environ["DATABASE_URL"]
        )
        yield _setup_env(admin_url, os.environ["REDIS_URL"])
        return

    from testcontainers.postgres import PostgresContainer
    from testcontainers.redis import RedisContainer

    with (
        PostgresContainer("postgres:17-alpine") as pg,
        RedisContainer("redis:7-alpine") as rds,
    ):
        admin_url = _normalize_url(pg.get_connection_url())
        redis_url = f"redis://{rds.get_container_host_ip()}:{rds.get_exposed_port(6379)}/0"
        yield _setup_env(admin_url, redis_url)


def _setup_env(admin_url: str, redis_url: str) -> Phase5Env:
    eng = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with eng.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS citext;"))
        for r, pw in ((MIGRATOR_USER, MIGRATOR_PASS), (APP_USER, APP_PASS)):
            if not conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname=:r"), {"r": r}).first():
                conn.execute(
                    text(
                        f"CREATE ROLE {r} LOGIN PASSWORD '{pw}' "
                        "NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;"
                    )
                )
        conn.execute(text(f"GRANT ALL ON SCHEMA public TO {MIGRATOR_USER};"))
        conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {APP_USER};"))
    eng.dispose()

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", _replace_creds(admin_url, MIGRATOR_USER, MIGRATOR_PASS))
    command.upgrade(cfg, "head")
    return Phase5Env(
        admin_url=admin_url,
        app_url=_replace_creds(admin_url, APP_USER, APP_PASS),
        redis_url=redis_url,
        storage=InMemoryPrivateStorage(),
    )


def _reg_login(client: TestClient, email: str, name: str) -> tuple[str, dict[str, object]]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"full_name": name, "email": email, "password": "StrongPassword#2026"},
    )
    assert reg.status_code == 201, reg.text
    lg = client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPassword#2026"})
    assert lg.status_code == 200, lg.text
    b = lg.json()
    return b["access_token"], b["user"]


def _provision_active_biz(
    client: TestClient,
    owner_tok: str,
    admin_uid: uuid.UUID,
    legal_name: str,
    storage: InMemoryPrivateStorage,
) -> tuple[uuid.UUID, str]:
    hdr = {"Authorization": f"Bearer {owner_tok}"}
    np_id = str(_seed_id("country.NP"))
    ind_id = str(_seed_id("industry.retail_wholesale"))
    cr = client.post(
        "/api/v1/onboarding/applications",
        headers=hdr,
        json={
            "legal_name": legal_name,
            "business_type": "private_limited",
            "country_id": np_id,
            "primary_industry_id": ind_id,
        },
    )
    assert cr.status_code == 201, cr.text
    app_id = uuid.UUID(cr.json()["id"])
    tid = uuid.UUID(cr.json()["tenant_id"])

    upd = client.put(
        "/api/v1/onboarding/applications/me",
        headers=hdr,
        json={
            "current_step": 6,
            "business_information": {
                "legal_name": legal_name,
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
        client.post(
            "/api/v1/onboarding/logo",
            headers=hdr,
            files={"file": ("logo.png", _make_png(), "image/png")},
        ).status_code
        == 201
    )
    for req in upd.json()["requirements"]:
        if req["is_required"]:
            assert (
                client.post(
                    "/api/v1/onboarding/documents",
                    headers=hdr,
                    data={"document_type": req["document_type"]},
                    files={"file": ("doc.pdf", _make_pdf_stub(), "application/pdf")},
                ).status_code
                == 201
            )
    sub = client.post("/api/v1/onboarding/applications/me/submit", headers=hdr)
    assert sub.status_code == 200, sub.text
    with get_session_factory()() as db:
        adm = db.get(User, admin_uid)
        assert adm is not None
        for d in sub.json()["documents"]:
            approve_document_admin(db, admin=adm, document_id=uuid.UUID(d["id"]))
        approve_and_activate_application(db, admin=adm, application_id=app_id, storage=storage)

    sw = client.post("/api/v1/tenants/switch", headers=hdr, json={"tenant_id": str(tid)})
    assert sw.status_code == 200, sw.text
    return tid, sw.json()["access_token"]


@pytest.mark.integration
def test_phase5_core_erp_concurrency_fifo_snapshots_and_rls(
    phase5_env: Phase5Env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("SECRET_KEY", "phase5-integration-secret-key-thirty-two-plus-chars")
    monkeypatch.setenv("DATABASE_URL", phase5_env.app_url)
    monkeypatch.setenv("REDIS_URL", phase5_env.redis_url)
    monkeypatch.setenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "100")
    get_settings.cache_clear()
    reset_database_state()
    reset_redis_client()

    import app.business.branding_service as bs_mod
    import app.business.service as svc_mod
    import app.business.verification_service as ver_mod
    import app.core.pdf_engine as pdf_mod

    monkeypatch.setattr(svc_mod, "get_object_storage", lambda: phase5_env.storage)
    monkeypatch.setattr(bs_mod, "get_object_storage", lambda: phase5_env.storage)
    monkeypatch.setattr(ver_mod, "get_object_storage", lambda: phase5_env.storage)
    monkeypatch.setattr(pdf_mod, "get_object_storage", lambda: phase5_env.storage)

    with TestClient(create_app(get_settings())) as client:
        _, adm_user = _reg_login(client, "adm.p5@example.com", "Admin P5")
        adm_uid = uuid.UUID(str(adm_user["id"]))
        eng = create_engine(phase5_env.admin_url)
        with eng.begin() as conn:
            conn.execute(
                text("UPDATE users SET is_platform_admin = true WHERE id = :u"), {"u": adm_uid}
            )
        eng.dispose()

        tok_a_raw, _ = _reg_login(client, "biz.a.p5@example.com", "Owner A")
        tid_a, tok_a = _provision_active_biz(
            client, tok_a_raw, adm_uid, "Kathmandu Mart Pvt Ltd", phase5_env.storage
        )
        hdr_a = {"Authorization": f"Bearer {tok_a}"}

        tok_b_raw, _ = _reg_login(client, "biz.b.p5@example.com", "Owner B")
        tid_b, tok_b = _provision_active_biz(
            client, tok_b_raw, adm_uid, "Pokhara Traders", phase5_env.storage
        )
        hdr_b = {"Authorization": f"Bearer {tok_b}"}

        # 1. Warehouses & Products (physical, service, variant, duplicate SKU, CSV/XLSX)
        w1 = client.post(
            "/api/v1/warehouses",
            headers=hdr_a,
            json={"code": "WH1", "name": "Central Depot", "is_default": True},
        )
        assert w1.status_code == 201, w1.text
        wh1_id = w1.json()["id"]
        w2 = client.post(
            "/api/v1/warehouses",
            headers=hdr_a,
            json={"code": "WH2", "name": "Lalitpur Store"},
        )
        assert w2.status_code == 201
        wh2_id = w2.json()["id"]

        prod_res = client.post(
            "/api/v1/products",
            headers=hdr_a,
            json={
                "sku": "TEA-001",
                "name": "Ilam Orthodox Tea",
                "product_type": "physical",
                "purchase_price": "100",
                "selling_price": "200",
                "tax_rate": "13",
                "costing_method": "fifo",
                "opening_stock": "0",
                "opening_warehouse_id": wh1_id,
                "min_stock_level": "4",
                "variants": [{"sku": "TEA-001-250G", "variant_name": "250g Pack"}],
            },
        )
        assert prod_res.status_code == 201, prod_res.text
        prod_id = prod_res.json()["id"]

        # Duplicate SKU rejected
        assert (
            client.post(
                "/api/v1/products",
                headers=hdr_a,
                json={"sku": "TEA-001", "name": "Dup Tea"},
            ).status_code
            == 409
        )

        # CSV Import & Export + XLSX Export
        csv_body = (
            b"sku,name,product_type,purchase_price,selling_price,tax_rate\n"
            b"COF-1,Gorkha Coffee,physical,300,500,13\n"
        )
        imp = client.post(
            "/api/v1/products/import",
            headers=hdr_a,
            files={"file": ("imp.csv", csv_body, "text/csv")},
        )
        assert imp.status_code == 200 and imp.json()["imported_count"] == 1
        assert client.get("/api/v1/products/export/csv", headers=hdr_a).status_code == 200
        xlsx = client.get("/api/v1/products/export/xlsx", headers=hdr_a)
        assert xlsx.status_code == 200 and xlsx.content.startswith(b"PK")

        # 2. FIFO costing verification: +5 @ 100, +5 @ 200 -> -6 costs (500 + 200)/6 = 116.6667
        adj1 = client.post(
            "/api/v1/inventory/adjustments",
            headers=hdr_a,
            json={
                "warehouse_id": wh1_id,
                "product_id": prod_id,
                "quantity_delta": "5",
                "unit_cost": "100",
                "movement_type": "opening_balance",
            },
        )
        assert adj1.status_code == 201
        adj2 = client.post(
            "/api/v1/inventory/adjustments",
            headers=hdr_a,
            json={
                "warehouse_id": wh1_id,
                "product_id": prod_id,
                "quantity_delta": "5",
                "unit_cost": "200",
                "movement_type": "stock_adjustment",
            },
        )
        assert adj2.status_code == 201
        fifo_out = client.post(
            "/api/v1/inventory/adjustments",
            headers=hdr_a,
            json={
                "warehouse_id": wh1_id,
                "product_id": prod_id,
                "quantity_delta": "-6",
            },
        )
        assert fifo_out.status_code == 201
        assert Decimal(fifo_out.json()["unit_cost"]) == Decimal("116.6667")
        assert Decimal(fifo_out.json()["balance_after"]) == Decimal("4.0000")

        # Negative stock prevention!
        neg = client.post(
            "/api/v1/inventory/adjustments",
            headers=hdr_a,
            json={"warehouse_id": wh1_id, "product_id": prod_id, "quantity_delta": "-99"},
        )
        assert neg.status_code == 409
        assert neg.json()["error"]["code"] == "INSUFFICIENT_STOCK"

        # 3. Warehouse transfer workflow: destination unchanged until receipt!
        tr = client.post(
            "/api/v1/inventory/transfers",
            headers=hdr_a,
            json={
                "source_warehouse_id": wh1_id,
                "destination_warehouse_id": wh2_id,
                "items": [{"product_id": prod_id, "quantity": "2"}],
            },
        )
        assert tr.status_code == 201
        tr_id = tr.json()["id"]
        assert (
            client.post(f"/api/v1/inventory/transfers/{tr_id}/dispatch", headers=hdr_a).status_code
            == 200
        )
        bal_mid = client.get(f"/api/v1/inventory?product_id={prod_id}", headers=hdr_a).json()
        by_wh_mid = {b["warehouse_id"]: Decimal(b["on_hand_qty"]) for b in bal_mid}
        assert by_wh_mid[wh1_id] == Decimal("2.0000")
        assert by_wh_mid.get(wh2_id, Decimal("0")) == Decimal("0")

        assert (
            client.post(f"/api/v1/inventory/transfers/{tr_id}/receive", headers=hdr_a).status_code
            == 200
        )
        bal_end = client.get(f"/api/v1/inventory?product_id={prod_id}", headers=hdr_a).json()
        by_wh_end = {b["warehouse_id"]: Decimal(b["on_hand_qty"]) for b in bal_end}
        assert by_wh_end[wh2_id] == Decimal("2.0000")

        # 4. Concurrent overselling proof using ThreadPoolExecutor against REAL PostgreSQL 17!
        conc_prod = client.post(
            "/api/v1/products",
            headers=hdr_a,
            json={
                "sku": "RACE-01",
                "name": "Limited Edition Item",
                "opening_stock": "10",
                "opening_warehouse_id": wh1_id,
            },
        ).json()
        conc_pid = uuid.UUID(conc_prod["id"])
        wh1_uuid = uuid.UUID(wh1_id)

        def _try_sell_three(_: int) -> bool:
            sf = get_session_factory()
            with sf() as s:
                set_tenant_context(s, tid_a)
                p = s.get(Product, conc_pid)
                assert p is not None
                try:
                    record_stock_movement(
                        s,
                        tenant_id=tid_a,
                        warehouse_id=wh1_uuid,
                        product=p,
                        movement_type="sales_dispatch",
                        quantity_delta=Decimal("-3"),
                    )
                    s.commit()
                    return True
                except AppError as exc:
                    s.rollback()
                    assert exc.code == "INSUFFICIENT_STOCK"
                    return False

        with ThreadPoolExecutor(max_workers=5) as pool:
            outcomes = list(pool.map(_try_sell_three, range(5)))
        assert outcomes.count(True) == 3
        assert outcomes.count(False) == 2

        race_bal = client.get(f"/api/v1/inventory?product_id={conc_pid}", headers=hdr_a).json()
        assert Decimal(race_bal[0]["on_hand_qty"]) == Decimal("1.0000")

        # 5. Customers (duplicate warning + credit limit), Suppliers
        c1 = client.post(
            "/api/v1/customers",
            headers=hdr_a,
            json={
                "full_name": "Sita Traders",
                "customer_type": "business",
                "phone": "9800000001",
                "credit_limit": "500",
            },
        )
        assert c1.status_code == 201
        cust_id = c1.json()["id"]
        c2 = client.post(
            "/api/v1/customers",
            headers=hdr_a,
            json={"full_name": "Sita Branch", "phone": "9800000001"},
        )
        assert c2.status_code == 201 and len(c2.json()["duplicate_warnings"]) == 1

        supp = client.post(
            "/api/v1/suppliers",
            headers=hdr_a,
            json={"business_name": "Eastern Tea Growers", "tax_identifier": "600112233"},
        )
        assert supp.status_code == 201
        supp_id = supp.json()["id"]

        # 6. Purchase PO confirm MUST NOT increase stock; partial GRN increases by received qty!
        po = client.post(
            "/api/v1/purchases",
            headers=hdr_a,
            json={
                "document_type": "purchase_order",
                "supplier_id": supp_id,
                "warehouse_id": wh1_id,
                "items": [{"product_id": prod_id, "quantity": "10", "unit_price": "150"}],
            },
        )
        assert po.status_code == 201
        po_id = po.json()["id"]
        po_item_id = po.json()["items"][0]["id"]
        assert client.post(f"/api/v1/purchases/{po_id}/confirm", headers=hdr_a).status_code == 200
        mid_stock = client.get(
            f"/api/v1/inventory?product_id={prod_id}&warehouse_id={wh1_id}", headers=hdr_a
        ).json()
        assert Decimal(mid_stock[0]["on_hand_qty"]) == Decimal("2.0000")

        # Partial GRN receipt (+4)
        grn1 = client.post(
            f"/api/v1/purchases/{po_id}/receive",
            headers=hdr_a,
            json={"items": [{"purchase_item_id": po_item_id, "quantity_received": "4"}]},
        )
        assert grn1.status_code == 201
        assert client.get(f"/api/v1/purchases/{po_id}", headers=hdr_a).json()["status"] == (
            "partially_received"
        )
        after_grn1 = client.get(
            f"/api/v1/inventory?product_id={prod_id}&warehouse_id={wh1_id}", headers=hdr_a
        ).json()
        assert Decimal(after_grn1[0]["on_hand_qty"]) == Decimal("6.0000")

        # Purchase return (-1) & PO PDF
        pret = client.post(
            f"/api/v1/purchases/{po_id}/returns",
            headers=hdr_a,
            json={
                "items": [{"purchase_item_id": po_item_id, "quantity": "1"}],
                "reason": "Damaged",
            },
        )
        assert pret.status_code == 201
        po_pdf = client.get(f"/api/v1/purchases/{po_id}/pdf", headers=hdr_a)
        assert po_pdf.status_code == 200 and po_pdf.content.startswith(b"%PDF")

        # 7. Quotation -> Convert to Order -> PDF
        qtn = client.post(
            "/api/v1/quotations",
            headers=hdr_a,
            json={"customer_id": cust_id, "items": [{"product_id": prod_id, "quantity": "1"}]},
        )
        assert qtn.status_code == 201
        qtn_id = qtn.json()["id"]
        assert client.get(f"/api/v1/quotations/{qtn_id}/pdf", headers=hdr_a).content.startswith(
            b"%PDF"
        )
        conv = client.post(f"/api/v1/quotations/{qtn_id}/convert", headers=hdr_a)
        assert conv.status_code == 200 and conv.json()["quotation_id"] == qtn_id

        # 8. Sales confirm, credit-limit block, immutable snapshot, cancel & return
        over_credit = client.post(
            "/api/v1/sales",
            headers=hdr_a,
            json={
                "customer_id": cust_id,
                "warehouse_id": wh1_id,
                "is_credit_sale": True,
                "paid_amount": "0",
                "confirm_immediately": True,
                "items": [{"product_id": prod_id, "quantity": "3"}],  # 600+tax > 500 limit
            },
        )
        assert over_credit.status_code == 409
        assert over_credit.json()["error"]["code"] == "CREDIT_LIMIT_EXCEEDED"

        sale = client.post(
            "/api/v1/sales",
            headers=hdr_a,
            json={
                "customer_id": cust_id,
                "warehouse_id": wh1_id,
                "paid_amount": "226",
                "confirm_immediately": True,
                "items": [{"product_id": prod_id, "quantity": "2"}],  # 400 + 52 tax = 452
            },
        )
        assert sale.status_code == 201, sale.text
        sale_id = sale.json()["id"]
        assert Decimal(sale.json()["grand_total"]) == Decimal("452.0000")
        assert Decimal(sale.json()["balance_due"]) == Decimal("226.0000")

        # Mutate product price AFTER sale -> historical sale line stays 200.0000!
        client.put(f"/api/v1/products/{prod_id}", headers=hdr_a, json={"selling_price": "999"})
        fetched_sale = client.get(f"/api/v1/sales/{sale_id}", headers=hdr_a).json()
        assert Decimal(fetched_sale["items"][0]["unit_price"]) == Decimal("200.0000")
        assert client.get(f"/api/v1/sales/{sale_id}/pdf", headers=hdr_a).content.startswith(b"%PDF")

        # Sales partial return (+1 stock) then cancel remaining
        sret = client.post(
            f"/api/v1/sales/{sale_id}/returns",
            headers=hdr_a,
            json={"items": [{"sales_item_id": fetched_sale["items"][0]["id"], "quantity": "1"}]},
        )
        assert sret.status_code == 201
        assert client.post(f"/api/v1/sales/{sale_id}/cancel", headers=hdr_a).status_code == 200

        # 9. Expense + approve + PDF
        exp = client.post(
            "/api/v1/expenses",
            headers=hdr_a,
            json={"description": "Store Electricity", "amount": "1000", "tax_amount": "0"},
        )
        assert exp.status_code == 201
        exp_id = exp.json()["id"]
        assert client.post(f"/api/v1/expenses/{exp_id}/approve", headers=hdr_a).status_code == 200
        assert client.get(f"/api/v1/expenses/{exp_id}/pdf", headers=hdr_a).content.startswith(
            b"%PDF"
        )

        # 10. Real-time Dashboard summary & analytics
        dash = client.get("/api/v1/dashboard/summary?preset=last_30_days", headers=hdr_a)
        assert dash.status_code == 200
        djson = dash.json()
        assert djson["total_customers"] == 2
        assert djson["total_suppliers"] == 1
        assert Decimal(djson["total_expenses"]) == Decimal("1000.00")
        assert client.get("/api/v1/dashboard/sales", headers=hdr_a).status_code == 200
        assert client.get("/api/v1/dashboard/purchases", headers=hdr_a).status_code == 200
        assert client.get("/api/v1/dashboard/inventory", headers=hdr_a).status_code == 200
        assert client.get("/api/v1/dashboard/expenses", headers=hdr_a).status_code == 200

        # 11. Cross-tenant isolation (Tenant B cannot see Tenant A's records!)
        assert client.get(f"/api/v1/products/{prod_id}", headers=hdr_b).status_code == 404
        assert client.get(f"/api/v1/sales/{sale_id}", headers=hdr_b).status_code == 404
        assert client.get("/api/v1/customers", headers=hdr_b).json()["total"] == 0

        # 12. Append-only RLS immutability check via restricted `erp_app` role
        app_eng = create_engine(phase5_env.app_url)
        with app_eng.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM products")).scalar_one() == 0
            assert conn.execute(text("SELECT count(*) FROM inventory_movements")).scalar_one() == 0
            conn.execute(
                text("SELECT set_config('app.current_tenant_id', :tid, true)"), {"tid": str(tid_a)}
            )
            upd_mov = conn.execute(text("UPDATE inventory_movements SET notes = 'hacked'"))
            del_mov = conn.execute(text("DELETE FROM inventory_movements"))
            upd_snap = conn.execute(
                text("UPDATE business_document_snapshots SET document_number = 'X'")
            )
            del_snap = conn.execute(text("DELETE FROM business_document_snapshots"))
            assert upd_mov.rowcount == 0 and del_mov.rowcount == 0
            assert upd_snap.rowcount == 0 and del_snap.rowcount == 0
            conn.rollback()
        app_eng.dispose()

        # Verify clean downgrade -> upgrade on 0005 migration!
        assert tid_b != tid_a
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
        cfg.set_main_option(
            "sqlalchemy.url", _replace_creds(phase5_env.admin_url, MIGRATOR_USER, MIGRATOR_PASS)
        )
        command.downgrade(cfg, "0004_branding_and_modules")
        command.upgrade(cfg, "head")
