"""FastAPI application factory and ASGI entrypoint for Universal ERP SaaS."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from app.database.redis import reset_redis_client
from app.database.session import reset_database_state


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(log_level=cfg.log_level, log_json=cfg.log_json)
    logger = get_logger("app.startup")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "application_starting",
            app_name=cfg.app_name,
            version=cfg.app_version,
            environment=cfg.environment,
        )
        yield
        reset_database_state()
        reset_redis_client()
        logger.info("application_stopped", app_name=cfg.app_name)

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description=(
            "Enterprise Multi-Industry, Multi-Tenant Universal ERP SaaS API "
            "(Phases 0-13, Industry Platform Selection & Strict Access Control, Brevo Email OTP)."
        ),
        openapi_url="/api/openapi.json" if cfg.docs_enabled else None,
        docs_url="/api/docs" if cfg.docs_enabled else None,
        redoc_url="/api/redoc" if cfg.docs_enabled else None,
        lifespan=lifespan,
    )

    # Order matters: middleware added last runs outermost.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-CSRF-Token",
            "X-Tenant-Context",
            "Idempotency-Key",
        ],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(SecurityHeadersMiddleware, enable_hsts=cfg.enable_hsts)
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=cfg.api_v1_prefix)

    return app


app = create_app()
