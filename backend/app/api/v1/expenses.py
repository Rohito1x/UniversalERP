"""Basic operational expense routes under /api/v1/expenses."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.database.session import get_db
from app.expenses.service import (
    ExpenseCategoryCreate,
    ExpenseCategoryOut,
    ExpenseCreate,
    ExpenseOut,
    ExpenseUpdate,
    create_expense,
    create_expense_category,
    get_expense,
    list_expense_categories,
    list_expenses,
    transition_expense,
    update_expense,
    upload_expense_receipt,
)
from app.inventory.schemas import PaginatedResponse
from app.sales.service import render_document_pdf_bytes

router = APIRouter(prefix="/expenses", tags=["Expenses"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="expenses",
        permission=perm,
    )
    return tid


@router.get("/categories", response_model=list[ExpenseCategoryOut])
def get_categories(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ExpenseCategoryOut]:
    tid = _auth(db, auth, "expenses:read")
    return [ExpenseCategoryOut.model_validate(c) for c in list_expense_categories(db, tid)]


@router.post("/categories", response_model=ExpenseCategoryOut, status_code=status.HTTP_201_CREATED)
def post_category(
    payload: ExpenseCategoryCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ExpenseCategoryOut:
    tid = _auth(db, auth, "expenses:write")
    return ExpenseCategoryOut.model_validate(
        create_expense_category(db, tenant_id=tid, payload=payload)
    )


@router.get("", response_model=PaginatedResponse)
def get_all_expenses(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> PaginatedResponse:
    tid = _auth(db, auth, "expenses:read")
    rows, total = list_expenses(db, tenant_id=tid, page=page, page_size=page_size)
    return PaginatedResponse(
        items=[ExpenseOut.model_validate(e) for e in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
def post_expense(
    payload: ExpenseCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ExpenseOut:
    tid = _auth(db, auth, "expenses:write")
    return ExpenseOut.model_validate(
        create_expense(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@router.get("/{expense_id}", response_model=ExpenseOut)
def get_single_expense(
    expense_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ExpenseOut:
    tid = _auth(db, auth, "expenses:read")
    return ExpenseOut.model_validate(get_expense(db, tid, expense_id))


@router.put("/{expense_id}", response_model=ExpenseOut)
def put_expense(
    expense_id: uuid.UUID,
    payload: ExpenseUpdate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ExpenseOut:
    tid = _auth(db, auth, "expenses:write")
    return ExpenseOut.model_validate(
        update_expense(db, tenant_id=tid, expense_id=expense_id, payload=payload)
    )


@router.post("/{expense_id}/{action}", response_model=ExpenseOut)
def post_expense_action(
    expense_id: uuid.UUID,
    action: str,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ExpenseOut:
    perm = "expenses:approve" if action in ("approve", "reject") else "expenses:write"
    tid = _auth(db, auth, perm)
    return ExpenseOut.model_validate(
        transition_expense(
            db, tenant_id=tid, actor_user_id=auth.user.id, expense_id=expense_id, action=action
        )
    )


@router.post("/{expense_id}/receipt", response_model=ExpenseOut)
async def post_receipt(
    expense_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
) -> ExpenseOut:
    tid = _auth(db, auth, "expenses:write")
    raw = await file.read(15 * 1024 * 1024)
    return ExpenseOut.model_validate(
        upload_expense_receipt(
            db, tenant_id=tid, expense_id=expense_id, raw_bytes=raw, raw_filename=file.filename
        )
    )


@router.get("/{expense_id}/pdf")
def get_expense_pdf(
    expense_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tid = _auth(db, auth, "expenses:read")
    pdf, fname = render_document_pdf_bytes(
        db, tenant_id=tid, document_type="expense", document_id=expense_id
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{fname}"'},
    )
