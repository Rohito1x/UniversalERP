"""Public-to-authenticated industry registry endpoints under /api/v1/industries."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth
from app.database.session import get_db
from app.modules.schemas import IndustryRegistryOut, IndustryWithModulesOut, ModuleCatalogItem
from app.modules.service import get_industry_detail, list_industries_public

router = APIRouter(prefix="/industries", tags=["Industry Registry"])


@router.get(
    "",
    response_model=list[IndustryRegistryOut],
    summary="List active industries and their default ERP module keys",
)
def list_industries(
    _auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[IndustryRegistryOut]:
    return list_industries_public(db)


@router.get(
    "/{industry_key}",
    response_model=IndustryWithModulesOut,
    summary="Fetch industry details with full default module metadata",
)
def get_industry(
    industry_key: str,
    _auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> IndustryWithModulesOut:
    return get_industry_detail(db, industry_key)


@router.get(
    "/{industry_key}/modules",
    response_model=list[ModuleCatalogItem],
    summary="List default ERP modules mapped to an industry",
)
def get_industry_modules(
    industry_key: str,
    _auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ModuleCatalogItem]:
    return get_industry_detail(db, industry_key).modules
