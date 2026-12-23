"""Real-time tenant-scoped ERP dashboard analytics endpoints."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.dashboard.service import (
    get_dashboard_summary,
    get_expense_analytics,
    get_inventory_analytics,
    get_purchase_analytics,
    get_sales_analytics,
)
from app.database.session import get_db

router = APIRouter(prefix="/dashboard", tags=["Dashboard Analytics"])


def _auth(db: Session, auth: AuthenticatedContext) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="dashboard",
        permission="dashboard:read",
    )
    return tid


@router.get("/summary")
def dashboard_summary(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    preset: str | None = Query(default="last_30_days"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> dict[str, Any]:
    tid = _auth(db, auth)
    return get_dashboard_summary(
        db, tenant_id=tid, preset=preset, date_from=date_from, date_to=date_to
    )


@router.get("/sales")
def dashboard_sales(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    preset: str | None = Query(default="last_30_days"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> dict[str, Any]:
    tid = _auth(db, auth)
    return get_sales_analytics(
        db, tenant_id=tid, preset=preset, date_from=date_from, date_to=date_to
    )


@router.get("/purchases")
def dashboard_purchases(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    preset: str | None = Query(default="last_30_days"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> dict[str, Any]:
    tid = _auth(db, auth)
    return get_purchase_analytics(
        db, tenant_id=tid, preset=preset, date_from=date_from, date_to=date_to
    )


@router.get("/inventory")
def dashboard_inventory(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth)
    return get_inventory_analytics(db, tid)


@router.get("/expenses")
def dashboard_expenses(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    preset: str | None = Query(default="last_30_days"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> dict[str, Any]:
    tid = _auth(db, auth)
    return get_expense_analytics(
        db, tenant_id=tid, preset=preset, date_from=date_from, date_to=date_to
    )
