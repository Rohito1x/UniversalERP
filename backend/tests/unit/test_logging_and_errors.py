"""Unit tests for log redaction, middleware headers, error envelopes, and meta API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import redact_sensitive_fields
from app.main import create_app


def test_log_redaction_strips_nested_sensitive_keys() -> None:
    event: dict[str, Any] = {
        "event": "test_event",
        "password": "plaintext-password",
        "authorization": "Bearer abc.def.ghi",
        "database_url": "postgresql+psycopg://erp_app:secret@db/erp",
        "nested": {
            "api_key": "sk_live_123",
            "safe_field": "ok",
        },
        "items": [{"refresh_token": "tok_xyz", "label": "device-1"}],
    }
    redacted = redact_sensitive_fields(None, "info", event)
    assert redacted["password"] == "[REDACTED]"
    assert redacted["authorization"] == "[REDACTED]"
    assert redacted["database_url"] == "[REDACTED]"
    assert redacted["nested"]["api_key"] == "[REDACTED]"
    assert redacted["nested"]["safe_field"] == "ok"
    assert redacted["items"][0]["refresh_token"] == "[REDACTED]"
    assert redacted["items"][0]["label"] == "device-1"


def test_liveness_and_security_headers(client: TestClient) -> None:
    resp = client.get("/api/v1/health/live", headers={"X-Request-ID": "req-12345"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "timestamp" in body
    assert resp.headers["X-Request-ID"] == "req-12345"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_invalid_request_id_header_is_replaced(client: TestClient) -> None:
    resp = client.get("/api/v1/health/live", headers={"X-Request-ID": "bad\nvalue;drop"})
    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] != "bad\nvalue;drop"
    assert len(resp.headers["X-Request-ID"]) == 36


def test_meta_endpoint_exposes_planned_domains(client: TestClient) -> None:
    resp = client.get("/api/v1/meta")
    assert resp.status_code == 200
    data = resp.json()
    assert data["api_version"] == "v1"
    assert data["phase"] == 1
    assert data["default_currency_code"] == "NPR"
    assert "accounting" in data["planned_domains"]
    assert "invoicing" in data["planned_domains"]
    assert "tenants" in data["planned_domains"]


def test_standardized_error_envelope_hides_unhandled_details(test_settings: Settings) -> None:
    app = create_app(test_settings)
    extra = APIRouter()

    @extra.get("/boom")
    def boom() -> None:
        raise RuntimeError("sensitive internal database password leaked here")

    @extra.get("/domain-err")
    def domain_err() -> None:
        raise AppError(code="INVALID_STATE", message="Action not allowed.", status_code=409)

    app.include_router(extra, prefix="/api/v1/test")

    with TestClient(app, raise_server_exceptions=False) as local_client:
        resp_500 = local_client.get("/api/v1/test/boom")
        assert resp_500.status_code == 500
        payload = resp_500.json()
        assert payload["error"]["code"] == "INTERNAL_SERVER_ERROR"
        assert "password" not in payload["error"]["message"].lower()
        assert payload["error"]["request_id"] is not None

        resp_409 = local_client.get("/api/v1/test/domain-err")
        assert resp_409.status_code == 409
        assert resp_409.json()["error"]["code"] == "INVALID_STATE"

        resp_404 = local_client.get("/api/v1/does-not-exist")
        assert resp_404.status_code == 404
        assert resp_404.json()["error"]["code"] == "NOT_FOUND"
