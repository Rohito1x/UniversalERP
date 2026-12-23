"""Super Admin global module & industry registry routes under /api/v1/admin."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, require_platform_admin
from app.database.session import get_db
from app.modules.admin_service import (
    create_industry_admin,
    create_module_admin,
    list_industries_admin,
    list_modules_admin,
    update_industry_admin,
    update_module_admin,
)
from app.modules.schemas import (
    AdminCreateIndustryRequest,
    AdminCreateModuleRequest,
    AdminModuleDetailOut,
    AdminUpdateIndustryRequest,
    AdminUpdateModuleRequest,
    IndustryRegistryOut,
)

router = APIRouter(prefix="/admin", tags=["Admin Module Registry"])


@router.get(
    "/modules",
    response_model=list[AdminModuleDetailOut],
    summary="List all global modules with dependencies and active tenant counts",
)
def admin_list_modules(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AdminModuleDetailOut]:
    return list_modules_admin(db, admin=auth.user)


@router.post(
    "/modules",
    response_model=AdminModuleDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new global ERP module (rejects dependency cycles)",
)
def admin_create_module(
    payload: AdminCreateModuleRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminModuleDetailOut:
    return create_module_admin(db, admin=auth.user, payload=payload)


@router.put(
    "/modules/{module_id}",
    response_model=AdminModuleDetailOut,
    summary="Update a global module definition, plan tier, or dependencies (cycle-checked)",
)
def admin_update_module(
    module_id: uuid.UUID,
    payload: AdminUpdateModuleRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminModuleDetailOut:
    return update_module_admin(db, admin=auth.user, module_id=module_id, payload=payload)


@router.get(
    "/industries",
    response_model=list[IndustryRegistryOut],
    summary="List all industries and default module mappings",
)
def admin_list_industries(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[IndustryRegistryOut]:
    return list_industries_admin(db, admin=auth.user)


@router.post(
    "/industries",
    response_model=IndustryRegistryOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new industry entry and assign default modules",
)
def admin_create_industry(
    payload: AdminCreateIndustryRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> IndustryRegistryOut:
    return create_industry_admin(db, admin=auth.user, payload=payload)


@router.put(
    "/industries/{industry_id}",
    response_model=IndustryRegistryOut,
    summary="Update industry metadata, status, or default module mappings",
)
def admin_update_industry(
    industry_id: uuid.UUID,
    payload: AdminUpdateIndustryRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> IndustryRegistryOut:
    return update_industry_admin(db, admin=auth.user, industry_id=industry_id, payload=payload)
