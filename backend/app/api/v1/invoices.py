"""Automated invoicing routes under /api/v1/invoices."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.database.session import get_db
from app.inventory.schemas import PaginatedResponse
from app.invoicing.service import (
    InvoiceCreate,
    InvoiceOut,
    InvoiceTemplateCreate,
    InvoiceTemplateOut,
    NoteCreate,
    NoteOut,
    cancel_invoice,
    create_credit_note,
    create_debit_note,
    create_invoice,
    create_invoice_template,
    create_share_link_token,
    get_invoice,
    issue_invoice,
    list_invoice_templates,
    list_invoices,
    render_invoice_pdf_bytes,
)

router = APIRouter(prefix="/invoices", tags=["Invoices"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="invoicing",
        permission=perm,
    )
    return tid


@router.get("/templates", response_model=list[InvoiceTemplateOut])
def get_templates(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[InvoiceTemplateOut]:
    tid = _auth(db, auth, "invoicing:read")
    return [InvoiceTemplateOut.model_validate(t) for t in list_invoice_templates(db, tid)]


@router.post("/templates", response_model=InvoiceTemplateOut, status_code=status.HTTP_201_CREATED)
def post_template(
    payload: InvoiceTemplateCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> InvoiceTemplateOut:
    tid = _auth(db, auth, "invoicing:write")
    return InvoiceTemplateOut.model_validate(
        create_invoice_template(db, tenant_id=tid, payload=payload)
    )


@router.get("", response_model=PaginatedResponse)
def get_all_invoices(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> PaginatedResponse:
    tid = _auth(db, auth, "invoicing:read")
    items, total = list_invoices(
        db, tenant_id=tid, status_filter=status_filter, page=page, page_size=page_size
    )
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def post_invoice(
    payload: InvoiceCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> InvoiceOut:
    perm = "invoicing:issue" if payload.issue_immediately else "invoicing:write"
    tid = _auth(db, auth, perm)
    return create_invoice(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)


@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_single_invoice(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> InvoiceOut:
    tid = _auth(db, auth, "invoicing:read")
    return get_invoice(db, tid, invoice_id)


@router.post("/{invoice_id}/issue", response_model=InvoiceOut)
def post_issue_invoice(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> InvoiceOut:
    tid = _auth(db, auth, "invoicing:issue")
    return issue_invoice(db, tenant_id=tid, actor_user_id=auth.user.id, invoice_id=invoice_id)


@router.post("/{invoice_id}/cancel", response_model=InvoiceOut)
def post_cancel_invoice(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> InvoiceOut:
    tid = _auth(db, auth, "invoicing:issue")
    return cancel_invoice(db, tenant_id=tid, actor_user_id=auth.user.id, invoice_id=invoice_id)


@router.post("/{invoice_id}/share")
def post_share_invoice(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, "invoicing:issue")
    token = create_share_link_token(db, tenant_id=tid, invoice_id=invoice_id)
    return {"share_token": token, "note": "Store or share securely; only the hash is persisted."}


@router.post(
    "/{invoice_id}/credit-notes", response_model=NoteOut, status_code=status.HTTP_201_CREATED
)
def post_credit_note(
    invoice_id: uuid.UUID,
    payload: NoteCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> NoteOut:
    tid = _auth(db, auth, "invoicing:issue")
    return NoteOut.model_validate(
        create_credit_note(
            db, tenant_id=tid, actor_user_id=auth.user.id, invoice_id=invoice_id, payload=payload
        )
    )


@router.post(
    "/{invoice_id}/debit-notes", response_model=NoteOut, status_code=status.HTTP_201_CREATED
)
def post_debit_note(
    invoice_id: uuid.UUID,
    payload: NoteCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> NoteOut:
    tid = _auth(db, auth, "invoicing:issue")
    return NoteOut.model_validate(
        create_debit_note(
            db, tenant_id=tid, actor_user_id=auth.user.id, invoice_id=invoice_id, payload=payload
        )
    )


@router.get("/{invoice_id}/pdf")
def get_invoice_pdf(
    invoice_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    paper_size: str | None = Query(default=None, pattern="^(a4|a5|thermal_58|thermal_80)$"),
) -> Response:
    tid = _auth(db, auth, "invoicing:read")
    pdf, fname = render_invoice_pdf_bytes(
        db, tenant_id=tid, invoice_id=invoice_id, paper_size=paper_size
    )
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{fname}"'},
    )
