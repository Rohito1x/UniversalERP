"""Phase 4 integration tests: dynamic branding, logo extraction, module DAG, Redis cache & RLS.

Runs against real PostgreSQL 17 (restricted `erp_app` role with NOBYPASSRLS) and Redis 7
via Testcontainers, proving tenant isolation, plan enforcement, dependency safety & caching.
"""

from __future__ import annotations

import colorsys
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
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.auth.models import User
from app.business.color_engine import hex_to_rgb
from app.business.storage import StorageError
from app.business.verification_service import (
    approve_and_activate_application,
    approve_document_admin,
)
from app.core.config import get_settings
from app.database.redis import build_tenant_key, get_redis_client, reset_redis_client
from app.database.session import get_session_factory, reset_database_state
from app.main import create_app
from app.modules.models import ModuleActivationHistory, TenantModule

BACKEND_DIR = Path(__file__).resolve().parents[2]
MIGRATOR_USER = "erp_migrator"
MIGRATOR_PASS = "migrator_p4_pw_only_123"
APP_USER = "erp_app"
APP_PASS = "app_p4_pw_only_123"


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


def _make_colored_png(rgb: tuple[int, int, int], size: int = 160) -> bytes:
    img = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    for y in range(24, size - 24):
        for x in range(24, size - 24):
            img.putpixel((x, y), (*rgb, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_pdf(label: str) -> bytes:
    return f"%PDF-1.4\n% {label}\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n".encode()


def _hue(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    h, _, _ = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    return h * 360.0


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


def _seed_id(key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_DNS, f"universal-erp.seed.{key}")


@dataclass(frozen=True)
class Phase4Env:
    admin_url: str
    app_url: str
    redis_url: str
    storage: InMemoryPrivateStorage


@pytest.fixture(scope="module")
def phase4_env() -> Generator[Phase4Env]:
    if os.getenv("TEST_USE_EXTERNAL_SERVICES", "0") == "1":
        admin_url = _normalize_url(
            os.getenv("TEST_ADMIN_DATABASE_URL")
            or os.getenv("MIGRATION_DATABASE_URL")
            or os.environ["DATABASE_URL"]
        )
        redis_url = os.environ["REDIS_URL"]
        yield _setup_env(admin_url, redis_url)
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


def _setup_env(admin_url: str, redis_url: str) -> Phase4Env:
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto;"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS citext;"))
        if not conn.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": MIGRATOR_USER}
        ).first():
            conn.execute(
                text(
                    f"CREATE ROLE {MIGRATOR_USER} LOGIN PASSWORD '{MIGRATOR_PASS}' "
                    "NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;"
                )
            )
        if not conn.execute(
            text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_USER}
        ).first():
            conn.execute(
                text(
                    f"CREATE ROLE {APP_USER} LOGIN PASSWORD '{APP_PASS}' "
                    "NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;"
                )
            )
        conn.execute(text(f"GRANT ALL ON SCHEMA public TO {MIGRATOR_USER};"))
        conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {APP_USER};"))
    admin_engine.dispose()

    migrator_url = _replace_creds(admin_url, MIGRATOR_USER, MIGRATOR_PASS)
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", migrator_url)
    command.upgrade(cfg, "head")

    return Phase4Env(
        admin_url=admin_url,
        app_url=_replace_creds(admin_url, APP_USER, APP_PASS),
        redis_url=redis_url,
        storage=InMemoryPrivateStorage(),
    )


def _register_and_login(
    client: TestClient, *, email: str, name: str, password: str = "StrongPass#2026"
) -> tuple[str, dict[str, object]]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"full_name": name, "email": email, "password": password},
    )
    assert reg.status_code == 201, reg.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    body = login.json()
    return body["access_token"], body["user"]


def _complete_and_activate_business(
    client: TestClient,
    *,
    owner_token: str,
    admin_user_id: uuid.UUID,
    legal_name: str,
    industry_slugs: list[str],
    logo_rgb: tuple[int, int, int],
    storage: InMemoryPrivateStorage,
) -> tuple[uuid.UUID, uuid.UUID]:
    hdr = {"Authorization": f"Bearer {owner_token}"}
    np_id = str(_seed_id("country.NP"))
    ind_ids = [str(_seed_id(f"industry.{slug}")) for slug in industry_slugs]

    create = client.post(
        "/api/v1/onboarding/applications",
        headers=hdr,
        json={
            "legal_name": legal_name,
            "business_type": "private_limited",
            "country_id": np_id,
            "primary_industry_id": ind_ids[0],
        },
    )
    assert create.status_code == 201, create.text
    app_data = create.json()
    app_id = uuid.UUID(app_data["id"])
    tenant_id = uuid.UUID(app_data["tenant_id"])

    upd = client.put(
        "/api/v1/onboarding/applications/me",
        headers=hdr,
        json={
            "current_step": 6,
            "business_information": {
                "legal_name": legal_name,
                "business_type": "private_limited",
                "country_id": np_id,
                "primary_industry_id": ind_ids[0],
                "industry_ids": ind_ids,
            },
            "tax_information": {
                "tax_identifier_type": "PAN",
                "pan_number": "601234567",
                "is_vat_registered": False,
            },
        },
    )
    assert upd.status_code == 200, upd.text

    logo = client.post(
        "/api/v1/onboarding/logo",
        headers=hdr,
        files={"file": ("logo.png", _make_colored_png(logo_rgb), "image/png")},
    )
    assert logo.status_code == 201, logo.text

    for req in upd.json()["requirements"]:
        if req["is_required"]:
            doc = client.post(
                "/api/v1/onboarding/documents",
                headers=hdr,
                data={"document_type": req["document_type"], "document_number": "REG-99"},
                files={"file": (f"{req['document_type']}.pdf", _make_pdf("ok"), "application/pdf")},
            )
            assert doc.status_code == 201, doc.text

    submit = client.post("/api/v1/onboarding/applications/me/submit", headers=hdr)
    assert submit.status_code == 200, submit.text

    # Approve docs & activate using restricted runtime session + admin user RLS check!
    sf = get_session_factory()
    with sf() as db:
        admin_user = db.get(User, admin_user_id)
        assert admin_user is not None
        for doc_row in submit.json()["documents"]:
            approve_document_admin(db, admin=admin_user, document_id=uuid.UUID(doc_row["id"]))
        detail = approve_and_activate_application(
            db, admin=admin_user, application_id=app_id, storage=storage
        )
        assert detail.application_status == "approved"
        assert detail.tenant_status == "active"

    return tenant_id, app_id


@pytest.mark.integration
def test_phase4_branding_modules_dag_cache_and_rls_end_to_end(
    phase4_env: Phase4Env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("SECRET_KEY", "phase4-integration-secret-key-thirty-two-plus-chars")
    monkeypatch.setenv("DATABASE_URL", phase4_env.app_url)
    monkeypatch.setenv("REDIS_URL", phase4_env.redis_url)
    monkeypatch.setenv("LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "100")
    get_settings.cache_clear()
    reset_database_state()
    reset_redis_client()

    import app.business.branding_service as bs_mod
    import app.business.service as svc_mod
    import app.business.verification_service as ver_mod

    monkeypatch.setattr(svc_mod, "get_object_storage", lambda: phase4_env.storage)
    monkeypatch.setattr(bs_mod, "get_object_storage", lambda: phase4_env.storage)
    monkeypatch.setattr(ver_mod, "get_object_storage", lambda: phase4_env.storage)

    app = create_app(get_settings())
    with TestClient(app) as client:
        # Promote a dedicated platform admin user (segregation of duties)
        admin_token, admin_user_dict = _register_and_login(
            client, email="platform.admin.p4@example.com", name="Platform Admin"
        )
        admin_user_id = uuid.UUID(str(admin_user_dict["id"]))
        admin_engine = create_engine(phase4_env.admin_url)
        with admin_engine.begin() as conn:
            conn.execute(
                text("UPDATE users SET is_platform_admin = true WHERE id = :uid"),
                {"uid": admin_user_id},
            )
        admin_engine.dispose()

        # Business A: Blue-logo Restaurant + Cafe (Free plan)
        tok_a, user_a = _register_and_login(client, email="owner.rest@example.com", name="Chef A")
        tid_a, _ = _complete_and_activate_business(
            client,
            owner_token=tok_a,
            admin_user_id=admin_user_id,
            legal_name="Himalayan Kitchen Pvt Ltd",
            industry_slugs=["restaurant_cafe"],
            logo_rgb=(29, 78, 216),  # vivid blue
            storage=phase4_env.storage,
        )

        # Business B: Orange-logo Education + Retail multi-industry (Free plan)
        tok_b, _ = _register_and_login(client, email="owner.edu@example.com", name="Principal B")
        tid_b, _ = _complete_and_activate_business(
            client,
            owner_token=tok_b,
            admin_user_id=admin_user_id,
            legal_name="Everest Academy & Store",
            industry_slugs=["education_school", "retail_wholesale"],
            logo_rgb=(234, 88, 12),  # vivid orange
            storage=phase4_env.storage,
        )

        # Switch both owners into their newly activated workspaces
        sw_a = client.post(
            "/api/v1/tenants/switch",
            headers={"Authorization": f"Bearer {tok_a}"},
            json={"tenant_id": str(tid_a)},
        )
        assert sw_a.status_code == 200, sw_a.text
        tok_a = sw_a.json()["access_token"]
        hdr_a = {"Authorization": f"Bearer {tok_a}"}

        sw_b = client.post(
            "/api/v1/tenants/switch",
            headers={"Authorization": f"Bearer {tok_b}"},
            json={"tenant_id": str(tid_b)},
        )
        assert sw_b.status_code == 200, sw_b.text
        tok_b = sw_b.json()["access_token"]
        hdr_b = {"Authorization": f"Bearer {tok_b}"}

        # 1. Verify automatic logo-extracted branding differs between Business A (blue) & B (orange)
        br_a = client.get("/api/v1/branding", headers=hdr_a)
        assert br_a.status_code == 200, br_a.text
        br_a_json = br_a.json()
        assert br_a_json["theme_source"] == "auto"
        assert 195 <= _hue(br_a_json["primary_color"]) <= 245
        assert "--brand-primary" in br_a_json["css_variables_light"]
        assert "--tenant-primary" in br_a_json["css_variables_dark"]

        br_b = client.get("/api/v1/branding", headers=hdr_b)
        assert br_b.status_code == 200, br_b.text
        br_b_json = br_b.json()
        assert 8 <= _hue(br_b_json["primary_color"]) <= 40

        # Confirm Redis cache keys are strictly tenant-scoped
        rds = get_redis_client()
        assert rds.get(build_tenant_key(tid_a, "branding", "latest_ver")) is not None
        assert rds.get(build_tenant_key(tid_b, "branding", "latest_ver")) is not None

        # 2. Verify automatic industry modules & multi-industry & paid-plan gating
        mods_a = client.get("/api/v1/modules/active", headers=hdr_a)
        assert mods_a.status_code == 200, mods_a.text
        keys_a = {m["module_key"] for m in mods_a.json()["modules"]}
        assert "digital_menu" in keys_a
        assert "table_management" in keys_a
        assert "restaurant_billing" in keys_a
        assert "student_management" not in keys_a
        # `kitchen_display` is starter-plan — MUST NOT silently activate on free plan!
        assert "kitchen_display" not in keys_a

        mods_b = client.get("/api/v1/modules/active", headers=hdr_b)
        assert mods_b.status_code == 200, mods_b.text
        keys_b = {m["module_key"] for m in mods_b.json()["modules"]}
        assert "student_management" in keys_b
        assert "examination" in keys_b
        assert "results" in keys_b
        # Strict Industry Platform Access Control: school_erp blocks unrelated retail modules
        assert "barcode_management" not in keys_b
        assert "pos" not in keys_b

        cross_plat = client.post("/api/v1/modules/pos/activate", headers=hdr_b)
        assert cross_plat.status_code == 403
        assert cross_plat.json()["error"]["code"] == "PLATFORM_MODULE_FORBIDDEN"

        # 3. Attempting paid module activation within school_erp on free plan fails 403
        paid_try = client.post("/api/v1/modules/parent_portal/activate", headers=hdr_b)
        assert paid_try.status_code == 403
        assert paid_try.json()["error"]["code"] == "PLAN_UPGRADE_REQUIRED"

        # 4. Deactivation safety: core locked, active dependent blocked, history preserved
        core_del = client.post("/api/v1/modules/dashboard/deactivate", headers=hdr_b)
        assert core_del.status_code == 409
        assert core_del.json()["error"]["code"] == "CORE_MODULE_LOCKED"

        dep_block = client.post("/api/v1/modules/examination/deactivate", headers=hdr_b)
        assert dep_block.status_code == 409
        assert dep_block.json()["error"]["code"] == "MODULE_HAS_ACTIVE_DEPENDENTS"

        # Configure examination before deactivating dependent -> config persists!
        cfg_bad = client.put(
            "/api/v1/modules/examination/configuration",
            headers=hdr_b,
            json={"configuration": {"__proto__": {"bad": True}}},
        )
        assert cfg_bad.status_code == 400

        cfg_ok = client.put(
            "/api/v1/modules/examination/configuration",
            headers=hdr_b,
            json={"configuration": {"grading_scale": "NEB_4_0", "pass_percent": 35}},
        )
        assert cfg_ok.status_code == 200

        assert client.post("/api/v1/modules/results/deactivate", headers=hdr_b).status_code == 200
        assert (
            client.post("/api/v1/modules/examination/deactivate", headers=hdr_b).status_code == 200
        )
        # Re-read config after deactivation: historical config preserved!
        cfg_after = client.get("/api/v1/modules/examination/configuration", headers=hdr_b)
        assert cfg_after.status_code == 200
        assert cfg_after.json()["configuration"]["grading_scale"] == "NEB_4_0"

        # Upgrade Tenant A to `professional` via admin DB and verify DAG auto-dep activation
        admin_engine = create_engine(phase4_env.admin_url)
        with admin_engine.begin() as conn:
            conn.execute(
                text("UPDATE tenants SET plan_tier = 'professional' WHERE id = :tid"),
                {"tid": tid_a},
            )
        admin_engine.dispose()

        # Deactivate ingredient_inventory first, then activate recipe_management (auto-dep!)
        client.post("/api/v1/modules/ingredient_inventory/deactivate", headers=hdr_a)
        act_recipe = client.post("/api/v1/modules/recipe_management/activate", headers=hdr_a)
        assert act_recipe.status_code == 200, act_recipe.text
        assert "ingredient_inventory" in act_recipe.json()["auto_activated_dependencies"]

        # 5. Manual branding override, preview, logo replace (keeps manual), and reset (auto)
        prev = client.post(
            "/api/v1/branding/preview",
            headers=hdr_a,
            json={"primary_color": "#16A34A", "theme_mode": "dark"},
        )
        assert prev.status_code == 200
        assert prev.json()["primary_color"] == "#16A34A"

        upd_br = client.put(
            "/api/v1/branding",
            headers=hdr_a,
            json={"primary_color": "#7C3AED", "theme_mode": "dark"},
        )
        assert upd_br.status_code == 200
        assert upd_br.json()["theme_source"] == "manual"
        assert upd_br.json()["primary_color"] == "#7C3AED"
        assert upd_br.json()["version"] > br_a_json["version"]

        # Replace logo with green image: keeps manual purple override, updates logo_id & swatches!
        rep_logo = client.post(
            "/api/v1/branding/logo",
            headers=hdr_a,
            files={"file": ("green.png", _make_colored_png((22, 163, 74)), "image/png")},
        )
        assert rep_logo.status_code == 201, rep_logo.text
        assert rep_logo.json()["theme_source"] == "manual"
        assert rep_logo.json()["primary_color"] == "#7C3AED"
        assert rep_logo.json()["logo_id"] != br_a_json["logo_id"]

        # Regenerate restores auto-extracted green hue from new logo!
        regen = client.post("/api/v1/branding/regenerate", headers=hdr_a)
        assert regen.status_code == 200
        assert regen.json()["theme_source"] == "auto"
        assert 115 <= _hue(regen.json()["primary_color"]) <= 165

        # Stream logo bytes returns valid PNG
        logo_bytes = client.get("/api/v1/branding/logo", headers=hdr_a)
        assert logo_bytes.status_code == 200
        assert logo_bytes.content.startswith(b"\x89PNG")

        # 6. Multi-business workspace switch refreshes branding & navigation cleanly
        user_a_id = uuid.UUID(str(user_a["id"]))
        admin_engine = create_engine(phase4_env.admin_url)
        with admin_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO tenant_users "
                    "(id, tenant_id, user_id, membership_role, membership_status) "
                    "VALUES (:id, :tid, :uid, 'viewer', 'active')"
                ),
                {"id": uuid.uuid4(), "tid": tid_b, "uid": user_a_id},
            )
        admin_engine.dispose()

        sw_to_b = client.post(
            "/api/v1/tenants/switch", headers=hdr_a, json={"tenant_id": str(tid_b)}
        )
        assert sw_to_b.status_code == 200
        hdr_a_on_b = {"Authorization": f"Bearer {sw_to_b.json()['access_token']}"}
        assert (
            client.get("/api/v1/branding", headers=hdr_a_on_b).json()["primary_color"]
            == (br_b_json["primary_color"])
        )
        # Viewer role cannot modify branding or modules!
        assert (
            client.put(
                "/api/v1/branding", headers=hdr_a_on_b, json={"primary_color": "#000000"}
            ).status_code
            == 403
        )
        assert client.post("/api/v1/modules/crm/activate", headers=hdr_a_on_b).status_code == 403

        # 7. Super Admin registry RBAC, cycle rejection & industry mapping
        assert client.get("/api/v1/admin/modules", headers=hdr_a).status_code == 403
        adm_hdr = {"Authorization": f"Bearer {admin_token}"}
        create_m = client.post(
            "/api/v1/admin/modules",
            headers=adm_hdr,
            json={
                "module_key": "solar_billing",
                "module_name": "Solar Billing",
                "category": "energy",
                "min_plan_tier": "free",
                "dependencies": [
                    {"dependency_module_key": "invoicing", "dependency_type": "required"}
                ],
            },
        )
        assert create_m.status_code == 201, create_m.text
        solar_id = create_m.json()["id"]

        # Self-cycle or indirect cycle rejected cleanly!
        cyc_m = client.post(
            "/api/v1/admin/modules",
            headers=adm_hdr,
            json={
                "module_key": "solar_analytics",
                "module_name": "Solar Analytics",
                "category": "energy",
                "dependencies": [
                    {"dependency_module_key": "solar_billing", "dependency_type": "required"}
                ],
            },
        )
        assert cyc_m.status_code == 201
        bad_cyc = client.put(
            f"/api/v1/admin/modules/{solar_id}",
            headers=adm_hdr,
            json={
                "dependencies": [
                    {"dependency_module_key": "solar_analytics", "dependency_type": "required"}
                ]
            },
        )
        assert bad_cyc.status_code == 400
        assert bad_cyc.json()["error"]["code"] == "DEPENDENCY_CYCLE_DETECTED"

        # Industries public endpoint lists seeded + created entries
        inds = client.get("/api/v1/industries", headers=hdr_a)
        assert inds.status_code == 200
        assert len(inds.json()) >= 10

        # 8. Direct PostgreSQL RLS enforcement checks as restricted `erp_app` (NOBYPASSRLS)
        app_engine = create_engine(phase4_env.app_url)
        app_session_factory = sessionmaker(bind=app_engine)
        with app_session_factory() as s:
            # Verify erp_app truly has NOBYPASSRLS
            rolbypass = s.execute(
                text("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user")
            ).scalar_one()
            assert rolbypass is False

            # Missing tenant context MUST expose ZERO rows from all 4 Phase 4 tenant tables!
            for tbl in (
                "tenant_branding",
                "tenant_industries",
                "tenant_modules",
                "module_activation_history",
            ):
                cnt = s.execute(text(f"SELECT count(*) FROM {tbl}")).scalar_one()
                assert cnt == 0, f"RLS leaked rows from {tbl} without tenant context!"

            # Non-admin write to global module_registry MUST be blocked by RLS!
            with pytest.raises(Exception, match="row-level security"):
                s.execute(
                    text(
                        "INSERT INTO module_registry "
                        "(id, module_key, module_name, category) "
                        "VALUES (:id, 'evil_mod', 'Evil', 'core')"
                    ),
                    {"id": uuid.uuid4()},
                )
            s.rollback()

            # Tenant A context can see Tenant A rows, ZERO Tenant B rows
            s.execute(
                text("SELECT set_config('app.current_tenant_id', :tid, true)"), {"tid": str(tid_a)}
            )
            tm_rows = s.execute(select(TenantModule)).scalars().all()
            hist_rows = s.execute(select(ModuleActivationHistory)).scalars().all()
            assert len(tm_rows) > 0 and all(r.tenant_id == tid_a for r in tm_rows)
            assert len(hist_rows) > 0 and all(r.tenant_id == tid_a for r in hist_rows)

        # Defense-in-depth cross-tenant storage guard check
        other_key = f"tenants/{tid_b}/branding/logo/fake.png"
        from app.business.storage import assert_key_belongs_to_tenant

        with pytest.raises(StorageError):
            assert_key_belongs_to_tenant(other_key, tid_a)

        app_engine.dispose()

        # Verify downgrade -> upgrade on 0004 migration cleanly succeeds!
        migrator_url = _replace_creds(phase4_env.admin_url, MIGRATOR_USER, MIGRATOR_PASS)
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
        cfg.set_main_option("sqlalchemy.url", migrator_url)
        command.downgrade(cfg, "0003_business_onboarding")
        command.upgrade(cfg, "head")
