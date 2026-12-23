"""Pydantic v2 schemas and services for basic operational expense recording (no GL posting)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_tenant_event
from app.business.file_security import validate_and_sanitize_document
from app.business.storage import ObjectStorageBackend, get_object_storage
from app.core.documents_models import BusinessDocumentSnapshot
from app.core.exceptions import AppError
from app.core.money import round_money
from app.core.pdf_engine import build_business_header_snapshot
from app.core.sequences import next_document_number
from app.expenses.models import Expense, ExpenseCategory


class ExpenseCategoryCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=120)


class ExpenseCategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    code: str
    name: str
    is_active: bool


class ExpenseCreate(BaseModel):
    category_id: uuid.UUID | None = None
    description: str = Field(..., min_length=1, max_length=300)
    amount: Decimal = Field(..., gt=0)
    tax_amount: Decimal = Field(default=Decimal("0"), ge=0)
    expense_date: date | None = None
    payment_method: str = Field(default="cash", max_length=40)
    vendor_name: str | None = Field(default=None, max_length=200)
    notes: str | None = None


class ExpenseUpdate(BaseModel):
    category_id: uuid.UUID | None = None
    description: str | None = Field(default=None, min_length=1, max_length=300)
    amount: Decimal | None = Field(default=None, gt=0)
    tax_amount: Decimal | None = Field(default=None, ge=0)
    expense_date: date | None = None
    payment_method: str | None = Field(default=None, max_length=40)
    vendor_name: str | None = Field(default=None, max_length=200)
    notes: str | None = None


class ExpenseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    expense_number: str
    category_id: uuid.UUID | None
    description: str
    amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    expense_date: date
    payment_method: str
    vendor_name: str | None
    attachment_filename: str | None
    notes: str | None
    status: str
    approved_at: datetime | None
    created_at: datetime


def create_expense_category(
    session: Session, *, tenant_id: uuid.UUID, payload: ExpenseCategoryCreate
) -> ExpenseCategory:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(ExpenseCategory.id).where(
            ExpenseCategory.tenant_id == tenant_id, ExpenseCategory.code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="CATEGORY_EXISTS", message="Expense category exists.", status_code=409)
    cat = ExpenseCategory(tenant_id=tenant_id, code=code, name=payload.name.strip())
    session.add(cat)
    session.flush()
    session.refresh(cat)
    session.commit()
    return cat


def list_expense_categories(session: Session, tenant_id: uuid.UUID) -> list[ExpenseCategory]:
    return list(
        session.execute(
            select(ExpenseCategory)
            .where(ExpenseCategory.tenant_id == tenant_id)
            .order_by(ExpenseCategory.name.asc())
        )
        .scalars()
        .all()
    )


def create_expense(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: ExpenseCreate
) -> Expense:
    exp_num = next_document_number(session, tenant_id=tenant_id, doc_type="expense", prefix="EXP")
    amt = round_money(payload.amount)
    tax = round_money(payload.tax_amount)
    tot = round_money(amt + tax)
    exp = Expense(
        tenant_id=tenant_id,
        expense_number=exp_num,
        category_id=payload.category_id,
        description=payload.description.strip(),
        amount=amt,
        tax_amount=tax,
        total_amount=tot,
        expense_date=payload.expense_date or date.today(),
        payment_method=payload.payment_method,
        vendor_name=payload.vendor_name,
        notes=payload.notes,
        status="draft",
        created_by=actor_user_id,
    )
    session.add(exp)
    session.flush()

    biz = build_business_header_snapshot(session, tenant_id)
    session.add(
        BusinessDocumentSnapshot(
            tenant_id=tenant_id,
            document_type="expense",
            document_id=exp.id,
            document_number=exp.expense_number,
            snapshot_json={
                "document_type": "expense",
                "document_title": "EXPENSE RECEIPT",
                "document_number": exp.expense_number,
                "document_date": exp.expense_date.isoformat(),
                "status": exp.status,
                "business": biz,
                "party": {"label": "Vendor / Payee", "name": exp.vendor_name or "General Expense"},
                "items": [
                    {
                        "name": exp.description,
                        "quantity": "1",
                        "unit_price": str(amt),
                        "discount_amount": "0",
                        "tax_amount": str(tax),
                        "line_total": str(tot),
                    }
                ],
                "totals": {
                    "subtotal": str(amt),
                    "discount_total": "0",
                    "tax_total": str(tax),
                    "grand_total": str(tot),
                },
                "notes": exp.notes,
            },
            created_by=actor_user_id,
        )
    )
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="expense.created",
        resource_type="expense",
        resource_id=str(exp.id),
    )
    session.refresh(exp)
    session.commit()
    return exp


def update_expense(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    expense_id: uuid.UUID,
    payload: ExpenseUpdate,
) -> Expense:
    exp = session.get(Expense, expense_id)
    if exp is None or exp.tenant_id != tenant_id:
        raise AppError(code="EXPENSE_NOT_FOUND", message="Expense not found.", status_code=404)
    if exp.status != "draft":
        raise AppError(
            code="EXPENSE_LOCKED",
            message=f"Only draft expenses can be edited (current: '{exp.status}').",
            status_code=409,
        )
    for f in (
        "category_id",
        "description",
        "expense_date",
        "payment_method",
        "vendor_name",
        "notes",
    ):
        val = getattr(payload, f)
        if val is not None:
            setattr(exp, f, val)
    if payload.amount is not None:
        exp.amount = round_money(payload.amount)
    if payload.tax_amount is not None:
        exp.tax_amount = round_money(payload.tax_amount)
    exp.total_amount = round_money(exp.amount + exp.tax_amount)
    session.flush()
    session.refresh(exp)
    session.commit()
    return exp


def transition_expense(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    expense_id: uuid.UUID,
    action: str,
) -> Expense:
    exp = session.get(Expense, expense_id)
    if exp is None or exp.tenant_id != tenant_id:
        raise AppError(code="EXPENSE_NOT_FOUND", message="Expense not found.", status_code=404)
    if action == "approve" and exp.status in ("draft", "submitted"):
        exp.status = "approved"
        exp.approved_by = actor_user_id
        exp.approved_at = datetime.now(tz=UTC)
        from app.accounting.service import post_expense_journal

        post_expense_journal(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            expense_id=exp.id,
            expense_number=exp.expense_number,
            entry_date=exp.expense_date,
            amount=exp.amount,
            tax_amount=exp.tax_amount,
            payment_method=exp.payment_method,
            description=exp.description,
        )
    elif action == "reject" and exp.status in ("draft", "submitted"):
        exp.status = "rejected"
    elif action == "submit" and exp.status == "draft":
        exp.status = "submitted"
    else:
        raise AppError(
            code="INVALID_TRANSITION", message="Invalid expense transition.", status_code=409
        )
    session.flush()
    session.refresh(exp)
    session.commit()
    return exp


def upload_expense_receipt(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    expense_id: uuid.UUID,
    raw_bytes: bytes,
    raw_filename: str | None,
    storage: ObjectStorageBackend | None = None,
) -> Expense:
    exp = session.get(Expense, expense_id)
    if exp is None or exp.tenant_id != tenant_id:
        raise AppError(code="EXPENSE_NOT_FOUND", message="Expense not found.", status_code=404)
    sanitized = validate_and_sanitize_document(raw_bytes=raw_bytes, raw_filename=raw_filename)
    key = f"tenants/{tenant_id}/expenses/{expense_id}/{uuid.uuid4()}.{sanitized.extension}"
    (storage or get_object_storage()).put_object(
        key=key, data=sanitized.data, content_type=sanitized.mime_type
    )
    exp.attachment_storage_key = key
    exp.attachment_mime_type = sanitized.mime_type
    exp.attachment_filename = sanitized.original_filename
    session.flush()
    session.refresh(exp)
    session.commit()
    return exp


def list_expenses(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[Expense], int]:
    stmt = select(Expense).where(Expense.tenant_id == tenant_id)
    total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = list(
        session.execute(
            stmt.order_by(Expense.expense_date.desc(), Expense.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return rows, total


def get_expense(session: Session, tenant_id: uuid.UUID, expense_id: uuid.UUID) -> Expense:
    exp = session.get(Expense, expense_id)
    if exp is None or exp.tenant_id != tenant_id:
        raise AppError(code="EXPENSE_NOT_FOUND", message="Expense not found.", status_code=404)
    return exp
