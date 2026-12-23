"""Unit tests for Phase 2 cryptographic primitives, JWT validation, MFA, and config guards."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pyotp
import pytest
from pydantic import ValidationError
from starlette.requests import Request

from app.auth.dependencies import validate_cookie_origin
from app.auth.schemas import RegisterRequest
from app.auth.security import (
    InvalidAccessTokenError,
    create_access_token,
    decode_access_token,
    decrypt_mfa_secret,
    encrypt_mfa_secret,
    generate_opaque_token,
    hash_password,
    hash_token,
    normalize_email,
    verify_password,
)
from app.core.config import Settings
from app.core.exceptions import AppError


def _fast_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "environment": "test",
        "secret_key": "unit-test-secret-key-at-least-thirty-two-chars",
        "jwt_access_token_ttl_minutes": 15,
        "argon2_time_cost": 1,
        "argon2_memory_cost_kib": 8192,
        "argon2_parallelism": 1,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def test_argon2id_hash_and_verify() -> None:
    cfg = _fast_settings()
    hashed = hash_password("StrongPass123", cfg)
    assert hashed.startswith("$argon2id$")
    assert "StrongPass123" not in hashed
    assert verify_password("StrongPass123", hashed, cfg) is True
    assert verify_password("WrongPass123", hashed, cfg) is False
    assert verify_password("StrongPass123", "not-a-valid-hash", cfg) is False


def test_opaque_token_and_sha256_hashing() -> None:
    t1 = generate_opaque_token(32)
    t2 = generate_opaque_token(32)
    assert t1 != t2
    assert len(t1) >= 40
    h1 = hash_token(t1)
    assert len(h1) == 64
    assert h1 != t1
    assert hash_token(t1) == h1


def test_jwt_lifecycle_and_tamper_rejection() -> None:
    cfg = _fast_settings()
    uid = uuid.uuid4()
    tid = uuid.uuid4()
    token, ttl = create_access_token(
        user_id=uid,
        session_identifier="sid-abc",
        active_tenant_id=tid,
        mfa_verified=True,
        settings=cfg,
    )
    assert ttl == 900
    claims = decode_access_token(token, cfg)
    assert claims.user_id == uid
    assert claims.session_identifier == "sid-abc"
    assert claims.active_tenant_id == tid
    assert claims.mfa_verified is True

    # Expired token rejected
    expired_token, _ = create_access_token(
        user_id=uid,
        session_identifier="sid-abc",
        settings=cfg,
        now=datetime.now(tz=UTC) - timedelta(minutes=30),
    )
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(expired_token, cfg)

    # Wrong secret rejected
    other_cfg = _fast_settings(secret_key="different-secret-key-at-least-thirty-two-chars")
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(token, other_cfg)

    # Unsigned alg=none token rejected
    forged_none = jwt.encode(
        {
            "sub": str(uid),
            "sid": "sid-abc",
            "jti": str(uuid.uuid4()),
            "typ": "access",
            "iss": cfg.jwt_issuer,
            "aud": cfg.jwt_audience,
            "iat": int(datetime.now(tz=UTC).timestamp()),
            "exp": int((datetime.now(tz=UTC) + timedelta(minutes=10)).timestamp()),
        },
        "",
        algorithm="none",
    )
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(forged_none, cfg)

    # Wrong typ rejected
    wrong_typ = jwt.encode(
        {
            "sub": str(uid),
            "sid": "sid-abc",
            "jti": str(uuid.uuid4()),
            "typ": "refresh",
            "iss": cfg.jwt_issuer,
            "aud": cfg.jwt_audience,
            "iat": int(datetime.now(tz=UTC).timestamp()),
            "exp": int((datetime.now(tz=UTC) + timedelta(minutes=10)).timestamp()),
        },
        cfg.resolved_jwt_secret,
        algorithm=cfg.jwt_algorithm,
    )
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(wrong_typ, cfg)


def test_mfa_secret_encryption_roundtrip() -> None:
    cfg = _fast_settings()
    secret = pyotp.random_base32()
    encrypted = encrypt_mfa_secret(secret, cfg)
    assert secret not in encrypted
    assert decrypt_mfa_secret(encrypted, cfg) == secret

    other_cfg = _fast_settings(secret_key="another-key-value-at-least-thirty-two-chars-long")
    with pytest.raises(ValueError, match="Unable to decrypt"):
        decrypt_mfa_secret(encrypted, other_cfg)


def test_password_strength_and_email_normalization() -> None:
    assert normalize_email("  Alice@Example.COM ") == "alice@example.com"
    with pytest.raises(ValidationError):
        RegisterRequest(full_name="Alice", email="alice@example.com", password="weak")
    with pytest.raises(ValidationError):
        RegisterRequest(full_name="Alice", email="alice@example.com", password="alllowercase123")
    req = RegisterRequest(full_name="Alice", email="alice@example.com", password="StrongPassword1")
    assert req.full_name == "Alice"


def test_production_requires_secure_cookies() -> None:
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        Settings(
            environment="production",
            cookie_secure=False,
            secret_key="9f8e7d6c5b4a392817263544536271809a8b7c6d",  # type: ignore[arg-type]
        )


def test_cookie_csrf_origin_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    evil_request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/refresh",
            "headers": [(b"origin", b"https://evil.attacker.com")],
        }
    )
    with pytest.raises(AppError) as exc_info:
        validate_cookie_origin(evil_request)
    assert exc_info.value.status_code == 403

    good_request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/auth/refresh",
            "headers": [(b"origin", b"http://localhost:3000")],
        }
    )
    validate_cookie_origin(good_request)
