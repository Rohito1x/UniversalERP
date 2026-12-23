"""Tenant-scoped module registry & activation routes under /api/v1/modules."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    AuthenticatedContext,
    get_current_auth,
    require_active_tenant_id,
)
from app.database.session import get_db
from app.modules.schemas import (
    ActiveModulesResponse,
    ModuleActionRequest,
    ModuleActionResponse,
    ModuleCatalogItem,
    ModuleConfigurationResponse,
    UpdateModuleConfigurationRequest,
)
from app.modules.service import (
    activate_tenant_module,
    deactivate_tenant_module,
    get_active_modules_payload,
    get_module_configuration,
    list_tenant_modules,
    update_module_configuration,
)

router = APIRouter(prefix="/modules", tags=["Universal Modules"])


@router.get(
    "",
    response_model=list[ModuleCatalogItem],
    summary="List ERP modules with workspace status, industry fit, and plan eligibility",
)
def list_modules(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ModuleCatalogItem]:
    tenant_id = require_active_tenant_id(auth)
    return list_tenant_modules(db, user_id=auth.user.id, tenant_id=tenant_id, filter_mode="all")


@router.get(
    "/available",
    response_model=list[ModuleCatalogItem],
    summary="List inactive modules eligible or available for activation",
)
def list_available_modules(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ModuleCatalogItem]:
    tenant_id = require_active_tenant_id(auth)
    return list_tenant_modules(
        db, user_id=auth.user.id, tenant_id=tenant_id, filter_mode="available"
    )


@router.get(
    "/active",
    response_model=ActiveModulesResponse,
    summary="Active modules, dynamic nav config, industries, and permissions (Web + Flutter)",
)
def list_active_modules(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ActiveModulesResponse:
    tenant_id = require_active_tenant_id(auth)
    return get_active_modules_payload(db, user_id=auth.user.id, tenant_id=tenant_id)


@router.post(
    "/{module_key}/activate",
    response_model=ModuleActionResponse,
    summary="Activate a module and eligible required dependencies (owner/admin only)",
)
def activate_module(
    module_key: str,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    payload: ModuleActionRequest | None = None,
) -> ModuleActionResponse:
    tenant_id = require_active_tenant_id(auth)
    return activate_tenant_module(
        db,
        user_id=auth.user.id,
        tenant_id=tenant_id,
        module_key=module_key,
        reason=payload.reason if payload else None,
    )


@router.post(
    "/{module_key}/deactivate",
    response_model=ModuleActionResponse,
    summary="Safely deactivate a module when no active module depends on it (preserves history)",
)
def deactivate_module(
    module_key: str,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    payload: ModuleActionRequest | None = None,
) -> ModuleActionResponse:
    tenant_id = require_active_tenant_id(auth)
    return deactivate_tenant_module(
        db,
        user_id=auth.user.id,
        tenant_id=tenant_id,
        module_key=module_key,
        reason=payload.reason if payload else None,
    )


@router.get(
    "/{module_key}/configuration",
    response_model=ModuleConfigurationResponse,
    summary="Fetch workspace configuration JSONB for a module",
)
def get_config(
    module_key: str,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ModuleConfigurationResponse:
    tenant_id = require_active_tenant_id(auth)
    return get_module_configuration(
        db, user_id=auth.user.id, tenant_id=tenant_id, module_key=module_key
    )


@router.put(
    "/{module_key}/configuration",
    response_model=ModuleConfigurationResponse,
    summary="Update workspace configuration JSONB for an active module (owner/admin only)",
)
def put_config(
    module_key: str,
    payload: UpdateModuleConfigurationRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ModuleConfigurationResponse:
    tenant_id = require_active_tenant_id(auth)
    return update_module_configuration(
        db,
        user_id=auth.user.id,
        tenant_id=tenant_id,
        module_key=module_key,
        configuration=payload.configuration,
    )
