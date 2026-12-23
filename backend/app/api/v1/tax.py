"""Configurable tax engine routes under /api/v1/tax."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.database.session import get_db
from app.taxation.service import (
    TaxConfigUpdateRequest,
    get_tax_configuration,
    get_tax_reports,
    resolve_effective_tax_rate,
    update_tax_configuration,
)

router = APIRouter(prefix="/tax", tags=["Tax"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="tax_config",
        permission=perm,
    )
    return tid


@router.get("/configuration")
def get_config(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, "tax:read")
    return get_tax_configuration(db, tid)


@router.put("/configuration")
def put_config(
    payload: TaxConfigUpdateRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, "tax:write")
    return update_tax_configuration(db, tenant_id=tid, payload=payload)


@router.get("/reports")
def get_reports(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> dict[str, Any]:
    tid = _auth(db, auth, "tax:read")
    return get_tax_reports(db, tenant_id=tid, date_from=date_from, date_to=date_to)


@router.get("/resolve")
def get_resolved_rate(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    category_code: str = Query(...),
    as_of_date: date | None = Query(default=None),
) -> dict[str, Any]:
    tid = _auth(db, auth, "tax:read")
    rate, recoverable, treatment = resolve_effective_tax_rate(
        db, tenant_id=tid, category_code=category_code, as_of_date=as_of_date or date.today()
    )
    return {
        "category_code": category_code.upper(),
        "as_of_date": (as_of_date or date.today()).isoformat(),
        "rate_percent": str(rate),
        "is_recoverable": recoverable,
        "tax_treatment": treatment,
    }
