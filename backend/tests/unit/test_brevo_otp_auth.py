"""Unit tests for Brevo Email OTP Authentication adapter, hashing & schemas."""

from __future__ import annotations

import json

import httpx
import pytest

from app.auth.brevo import BrevoAuthEmailDispatcher, is_brevo_configured
from app.auth.otp_service import (
    OtpVerifyPayload,
    generate_numeric_otp,
    hash_otp_code,
    verify_otp_digest,
)
from app.core.config import Settings
from app.core.exceptions import AppError


def test_numeric_otp_format_and_entropy() -> None:
    codes = {generate_numeric_otp(6) for _ in range(25)}
    assert len(codes) > 10
    for c in codes:
        assert len(c) == 6
        assert c.isdigit()

    code8 = generate_numeric_otp(8)
    assert len(code8) == 8 and code8.isdigit()

    with pytest.raises(ValueError):
        generate_numeric_otp(4)


def test_hmac_otp_hashing_salted_and_constant_time() -> None:
    secret = "test-secret-key-at-least-32-chars-long"
    h1 = hash_otp_code(code="123456", salt="salt-a", secret=secret)
    h2 = hash_otp_code(code="123456", salt="salt-b", secret=secret)
    assert h1 != h2
    assert "123456" not in h1
    assert verify_otp_digest(code="123456", salt="salt-a", expected_hash=h1, secret=secret)
    assert not verify_otp_digest(code="654321", salt="salt-a", expected_hash=h1, secret=secret)
    assert not verify_otp_digest(code="123456", salt="salt-a", expected_hash=h1, secret="wrong")


def test_brevo_unconfigured_dev_vs_prod() -> None:
    dev_cfg = Settings(environment="development", brevo_api_key=None, brevo_sender_email=None)
    assert not is_brevo_configured(dev_cfg)
    res = BrevoAuthEmailDispatcher(dev_cfg).send_otp_code(
        to_email="user@example.com", otp_code="123456", purpose="login", expires_minutes=10
    )
    assert res.delivered is False
    assert res.provider == "unconfigured"

    prod_cfg = Settings(
        environment="production",
        debug=False,
        cookie_secure=True,
        secret_key="a" * 40,
        brevo_api_key=None,
        brevo_sender_email=None,
    )
    with pytest.raises(AppError) as exc:
        BrevoAuthEmailDispatcher(prod_cfg).send_otp_code(
            to_email="user@example.com", otp_code="123456", purpose="login", expires_minutes=10
        )
    assert exc.value.code == "BREVO_NOT_CONFIGURED"
    assert exc.value.status_code == 503


def test_brevo_adapter_payload_and_headers() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("api-key")
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(201, json={"messageId": "<brevo-msg-123@example>"})

    cfg = Settings(
        environment="development",
        brevo_api_key="xkeysib-test-only",
        brevo_sender_email="noreply@universalerp.test",
        brevo_sender_name="Universal ERP",
    )
    assert is_brevo_configured(cfg)
    res = BrevoAuthEmailDispatcher(cfg, transport=httpx.MockTransport(handler)).send_otp_code(
        to_email="owner@hotel.test", otp_code="482910", purpose="login", expires_minutes=10
    )
    assert res.delivered is True
    assert res.provider == "brevo"
    assert res.message_id == "<brevo-msg-123@example>"
    assert captured["url"] == "https://api.brevo.com/v3/smtp/email"
    assert captured["api_key"] == "xkeysib-test-only"
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["to"] == [{"email": "owner@hotel.test"}]
    assert "482910" in body["textContent"]


def test_otp_verify_payload_rejects_non_numeric() -> None:
    with pytest.raises(ValueError):
        OtpVerifyPayload(email="a@b.com", code="abc123", purpose="login")
    valid = OtpVerifyPayload(email="a@b.com", code="123456", purpose="login")
    assert valid.code == "123456"
