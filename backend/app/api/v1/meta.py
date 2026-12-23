"""Non-sensitive platform metadata endpoint under /api/v1/meta."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import get_settings

router = APIRouter(tags=["Metadata"])

DOMAIN_MODULES: tuple[str, ...] = (
    "auth",
    "tenants",
    "business",
    "branches",
    "industries",
    "modules",
    "dashboard",
    "crm",
    "sales",
    "pos",
    "purchases",
    "inventory",
    "accounting",
    "invoicing",
    "taxation",
    "expenses",
    "hr",
    "payroll",
    "subscriptions",
    "payments",
    "integrations",
    "notifications",
    "admin",
    "reports",
    "audit",
)


class PlatformMetaResponse(BaseModel):
    name: str
    version: str
    api_version: str
    environment: str
    phase: int
    default_country_code: str
    default_currency_code: str
    default_timezone: str
    planned_domains: list[str]


@router.get(
    "/meta",
    response_model=PlatformMetaResponse,
    summary="Platform foundation metadata",
)
def get_meta() -> PlatformMetaResponse:
    """Return non-sensitive build and configuration metadata."""
    settings = get_settings()
    return PlatformMetaResponse(
        name=settings.app_name,
        version=settings.app_version,
        api_version="v1",
        environment=settings.environment,
        phase=1,
        default_country_code=settings.default_country_code,
        default_currency_code=settings.default_currency_code,
        default_timezone=settings.default_timezone,
        planned_domains=list(DOMAIN_MODULES),
    )
