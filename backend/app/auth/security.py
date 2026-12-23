"""Cryptographic primitives: Argon2id passwords, JWT access tokens, opaque tokens, MFA Fernet."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import Settings, get_settings


class InvalidAccessTokenError(Exception):
    """Raised when a JWT access token is invalid, malformed, or expired."""


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    session_identifier: str
    active_tenant_id: uuid.UUID | None
    jti: str
    mfa_verified: bool
    expires_at: datetime


def _build_password_hasher(settings: Settings) -> PasswordHasher:
    return PasswordHasher(
        time_cost=settings.argon2_time_cost,
        memory_cost=settings.argon2_memory_cost_kib,
        parallelism=settings.argon2_parallelism,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    )


@lru_cache(maxsize=4)
def _cached_hasher(time_cost: int, memory_cost: int, parallelism: int) -> PasswordHasher:
    return PasswordHasher(
        time_cost=time_cost,
        memory_cost=memory_cost,
        parallelism=parallelism,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    )


def get_password_hasher(settings: Settings | None = None) -> PasswordHasher:
    cfg = settings or get_settings()
    return _cached_hasher(cfg.argon2_time_cost, cfg.argon2_memory_cost_kib, cfg.argon2_parallelism)


@lru_cache(maxsize=4)
def _dummy_password_hash(time_cost: int, memory_cost: int, parallelism: int) -> str:
    hasher = _cached_hasher(time_cost, memory_cost, parallelism)
    return hasher.hash(secrets.token_urlsafe(32))


def hash_password(plain_password: str, settings: Settings | None = None) -> str:
    """Hash a plaintext password using Argon2id."""
    return get_password_hasher(settings).hash(plain_password)


def verify_password(
    plain_password: str, password_hash: str, settings: Settings | None = None
) -> bool:
    """Constant-time Argon2id password verification."""
    try:
        return get_password_hasher(settings).verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password(plain_password: str, settings: Settings | None = None) -> None:
    """Burn equivalent Argon2id time on unknown-email logins to resist timing enumeration."""
    cfg = settings or get_settings()
    dummy = _dummy_password_hash(
        cfg.argon2_time_cost, cfg.argon2_memory_cost_kib, cfg.argon2_parallelism
    )
    verify_password(plain_password, dummy, cfg)


def needs_password_rehash(password_hash: str, settings: Settings | None = None) -> bool:
    try:
        return get_password_hasher(settings).check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a high-entropy URL-safe CSPRNG token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest for storing opaque high-entropy tokens securely."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def normalize_email(email: str) -> str:
    return email.strip().lower()


def create_access_token(
    *,
    user_id: uuid.UUID,
    session_identifier: str,
    active_tenant_id: uuid.UUID | None = None,
    mfa_verified: bool = False,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> tuple[str, int]:
    """Create a signed short-lived JWT access token. Returns ``(token, expires_in_seconds)``."""
    cfg = settings or get_settings()
    issued_at = now or datetime.now(tz=UTC)
    ttl = timedelta(minutes=cfg.jwt_access_token_ttl_minutes)
    expires_at = issued_at + ttl

    amr = ["pwd", "totp"] if mfa_verified else ["pwd"]
    payload: dict[str, object] = {
        "sub": str(user_id),
        "sid": session_identifier,
        "jti": str(uuid.uuid4()),
        "typ": "access",
        "amr": amr,
        "iss": cfg.jwt_issuer,
        "aud": cfg.jwt_audience,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    if active_tenant_id is not None:
        payload["tid"] = str(active_tenant_id)

    token = jwt.encode(payload, cfg.resolved_jwt_secret, algorithm=cfg.jwt_algorithm)
    return token, int(ttl.total_seconds())


def decode_access_token(token: str, settings: Settings | None = None) -> AccessTokenClaims:
    """Validate signature, algorithm, issuer, audience, expiry, and claims of a JWT."""
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(
            token,
            cfg.resolved_jwt_secret,
            algorithms=[cfg.jwt_algorithm],
            issuer=cfg.jwt_issuer,
            audience=cfg.jwt_audience,
            options={"require": ["sub", "sid", "jti", "typ", "iat", "exp", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidAccessTokenError("Invalid or expired access token.") from exc

    if payload.get("typ") != "access":
        raise InvalidAccessTokenError("Unexpected token type.")

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        session_identifier = str(payload["sid"])
        raw_tid = payload.get("tid")
        active_tenant_id = uuid.UUID(str(raw_tid)) if raw_tid else None
        jti = str(payload["jti"])
        exp_ts = int(payload["exp"])
    except (ValueError, TypeError, KeyError) as exc:
        raise InvalidAccessTokenError("Malformed access token claims.") from exc

    amr = payload.get("amr") or []
    mfa_verified = isinstance(amr, list) and "totp" in amr

    return AccessTokenClaims(
        user_id=user_id,
        session_identifier=session_identifier,
        active_tenant_id=active_tenant_id,
        jti=jti,
        mfa_verified=mfa_verified,
        expires_at=datetime.fromtimestamp(exp_ts, tz=UTC),
    )


def _derive_fernet(settings: Settings) -> Fernet:
    if settings.mfa_encryption_key is not None:
        return Fernet(settings.mfa_encryption_key.get_secret_value().encode("utf-8"))
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"universal-erp-mfa-key-v1",
        info=b"user-mfa-totp-secret",
    )
    key_bytes = hkdf.derive(settings.secret_key.get_secret_value().encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(key_bytes))


def encrypt_mfa_secret(plain_secret: str, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    return _derive_fernet(cfg).encrypt(plain_secret.encode("utf-8")).decode("utf-8")


def decrypt_mfa_secret(encrypted_secret: str, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    try:
        return _derive_fernet(cfg).decrypt(encrypted_secret.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt MFA secret.") from exc
