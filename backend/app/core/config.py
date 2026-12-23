"""Application settings loaded and validated via Pydantic Settings.

All credential-bearing URLs and keys use ``SecretStr`` so accidental ``repr()``
calls or config dumps never leak secrets into logs or API responses.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "staging", "production", "test"]

_PLACEHOLDER_MARKERS = ("change_me", "changeme", "replace_me", "example_secret")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application identity
    app_name: str = "Universal ERP SaaS"
    app_version: str = "0.1.0"
    api_v1_prefix: str = "/api/v1"
    environment: Environment = "development"
    debug: bool = False
    enable_api_docs: bool = True
    log_level: str = "INFO"
    log_json: bool = True
    enable_hsts: bool = False

    # Security
    secret_key: SecretStr = Field(
        default=SecretStr("local-dev-only-insecure-key-replace-before-production")
    )
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Authentication, JWT, Cookies, Rate Limiting & MFA (Phase 2)
    jwt_algorithm: Literal["HS256", "RS256", "EdDSA"] = "HS256"
    jwt_issuer: str = "universal-erp-saas"
    jwt_audience: str = "universal-erp-api"
    jwt_secret_key: SecretStr | None = None
    jwt_access_token_ttl_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_ttl_days: int = Field(default=14, ge=1, le=90)
    email_verification_ttl_hours: int = Field(default=24, ge=1, le=168)
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=240)
    mfa_encryption_key: SecretStr | None = None
    require_verified_email_for_login: bool = False
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None
    login_rate_limit_max_attempts: int = Field(default=10, ge=1, le=200)
    login_rate_limit_window_seconds: int = Field(default=300, ge=10, le=3600)
    forgot_password_rate_limit_max_attempts: int = Field(default=5, ge=1, le=100)
    account_lockout_max_failures: int = Field(default=5, ge=1, le=50)
    account_lockout_duration_seconds: int = Field(default=900, ge=30, le=86400)
    argon2_time_cost: int = Field(default=3, ge=1, le=10)
    argon2_memory_cost_kib: int = Field(default=65536, ge=8192, le=524288)
    argon2_parallelism: int = Field(default=2, ge=1, le=8)

    # Brevo transactional email & Email OTP authentication
    brevo_api_key: SecretStr | None = None
    brevo_api_url: str = "https://api.brevo.com/v3/smtp/email"
    brevo_sender_email: str | None = None
    brevo_sender_name: str = "Universal ERP SaaS"
    brevo_timeout_seconds: float = Field(default=10.0, ge=1.0, le=30.0)
    otp_code_length: int = Field(default=6, ge=6, le=8)
    otp_ttl_minutes: int = Field(default=10, ge=1, le=30)
    otp_max_attempts: int = Field(default=5, ge=1, le=10)
    otp_resend_cooldown_seconds: int = Field(default=60, ge=10, le=300)
    otp_rate_limit_max_requests: int = Field(default=5, ge=1, le=50)
    otp_rate_limit_window_seconds: int = Field(default=300, ge=30, le=3600)

    # Nepal-first global defaults
    default_country_code: str = "NP"
    default_currency_code: str = "NPR"
    default_timezone: str = "Asia/Kathmandu"

    # PostgreSQL (runtime connects as least-privilege erp_app role, NOBYPASSRLS)
    database_url: SecretStr = Field(
        default=SecretStr("postgresql+psycopg://erp_app:erp_app@localhost:5432/universal_erp")
    )
    migration_database_url: SecretStr | None = None
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=100)
    db_pool_timeout: int = Field(default=30, ge=1, le=120)
    db_pool_recycle: int = Field(default=1800, ge=60, le=86400)
    db_statement_timeout_ms: int = Field(default=15000, ge=500, le=300000)

    # Redis & Celery
    redis_url: SecretStr = Field(default=SecretStr("redis://localhost:6379/0"))
    celery_broker_url: SecretStr | None = None
    celery_result_backend: SecretStr | None = None
    redis_key_prefix: str = "erp"

    # S3-compatible object storage & upload security (Phase 3)
    s3_endpoint_url: str | None = None
    s3_region: str = "ap-south-1"
    s3_bucket_name: str = "universal-erp-dev"
    s3_access_key_id: str | None = None
    s3_secret_access_key: SecretStr | None = None
    s3_presigned_url_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    logo_max_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)
    document_max_bytes: int = Field(default=15 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    clamav_host: str | None = None
    clamav_port: int = Field(default=3310, ge=1, le=65535)

    @field_validator("cookie_domain", "clamav_host", "brevo_sender_email", mode="before")
    @classmethod
    def empty_str_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = value.upper()
        if upper not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(allowed)}")
        return upper

    @field_validator("default_country_code")
    @classmethod
    def normalize_country_code(cls, value: str) -> str:
        code = value.strip().upper()
        if len(code) != 2 or not code.isalpha():
            raise ValueError("DEFAULT_COUNTRY_CODE must be an ISO 3166-1 alpha-2 code")
        return code

    @field_validator("default_currency_code")
    @classmethod
    def normalize_currency_code(cls, value: str) -> str:
        code = value.strip().upper()
        if len(code) != 3 or not code.isalpha():
            raise ValueError("DEFAULT_CURRENCY_CODE must be an ISO 4217 alpha-3 code")
        return code

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [item.strip() for item in self.cors_origins.split(",") if item.strip()]
        if "*" in origins:
            raise ValueError("Wildcard '*' is forbidden in CORS_ORIGINS with credentials enabled")
        return origins

    @property
    def resolved_celery_broker_url(self) -> str:
        if self.celery_broker_url is not None:
            raw = self.celery_broker_url.get_secret_value().strip()
            if raw:
                return raw
        return self.redis_url.get_secret_value()

    @property
    def resolved_celery_result_backend(self) -> str:
        if self.celery_result_backend is not None:
            raw = self.celery_result_backend.get_secret_value().strip()
            if raw:
                return raw
        return self.redis_url.get_secret_value()

    @property
    def docs_enabled(self) -> bool:
        return self.enable_api_docs and self.environment != "production"

    @property
    def resolved_jwt_secret(self) -> str:
        if self.jwt_secret_key is not None:
            raw = self.jwt_secret_key.get_secret_value().strip()
            if raw:
                return raw
        return self.secret_key.get_secret_value()

    @model_validator(mode="after")
    def validate_production_safety(self) -> Settings:
        # Always validate CORS allowlist early at startup.
        _ = self.cors_origin_list

        if self.environment == "production":
            if self.debug:
                raise ValueError("DEBUG must be false in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            raw_secret = self.secret_key.get_secret_value()
            if len(raw_secret) < 32:
                raise ValueError("SECRET_KEY must be at least 32 characters in production")
            lowered = raw_secret.lower()
            if any(marker in lowered for marker in _PLACEHOLDER_MARKERS) or "insecure" in lowered:
                raise ValueError(
                    "SECRET_KEY must be replaced with a strong random value in production"
                )
            if self.jwt_secret_key is not None and len(self.jwt_secret_key.get_secret_value()) < 32:
                raise ValueError("JWT_SECRET_KEY must be at least 32 characters in production")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance (call ``get_settings.cache_clear()`` in tests)."""
    return Settings()
