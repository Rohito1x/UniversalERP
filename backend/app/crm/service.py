"""Customer and supplier management services with live balances & duplicate detection."""

from __future__ import annotations

import csv
import io
import uuid
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record_tenant_event
from app.core.exceptions import AppError
from app.core.money import round_money
from app.core.sequences import next_document_number
from app.crm.models import Customer, CustomerAddress, Supplier
from app.crm.schemas import (
    AddressOut,
    CustomerCreate,
    CustomerOut,
    CustomerUpdate,
    SupplierCreate,
    SupplierOut,
    SupplierUpdate,
)
from app.purchases.models import PurchaseDocument
from app.sales.models import SalesDocument


def _compute_customer_balance(session: Session, cust: Customer) -> Decimal:
    due = session.execute(
        select(func.coalesce(func.sum(SalesDocument.balance_due), 0)).where(
            SalesDocument.tenant_id == cust.tenant_id,
            SalesDocument.customer_id == cust.id,
            SalesDocument.status.in_(("confirmed", "partially_paid")),
        )
    ).scalar_one()
    return round_money(cust.opening_balance + Decimal(str(due)))


def _compute_supplier_payable(session: Session, supp: Supplier) -> Decimal:
    due = session.execute(
        select(func.coalesce(func.sum(PurchaseDocument.balance_due), 0)).where(
            PurchaseDocument.tenant_id == supp.tenant_id,
            PurchaseDocument.supplier_id == supp.id,
            PurchaseDocument.status.in_(("confirmed", "partially_received", "received")),
        )
    ).scalar_one()
    return round_money(supp.opening_balance + Decimal(str(due)))


def _build_customer_out(
    session: Session, cust: Customer, *, warnings: list[str] | None = None
) -> CustomerOut:
    addrs = list(
        session.execute(select(CustomerAddress).where(CustomerAddress.customer_id == cust.id))
        .scalars()
        .all()
    )
    return CustomerOut(
        id=cust.id,
        customer_code=cust.customer_code,
        customer_type=cust.customer_type,
        full_name=cust.full_name,
        contact_person=cust.contact_person,
        email=cust.email,
        phone=cust.phone,
        alternate_phone=cust.alternate_phone,
        country=cust.country,
        province=cust.province,
        district=cust.district,
        municipality=cust.municipality,
        tax_identifier=cust.tax_identifier,
        credit_limit=cust.credit_limit,
        payment_terms_days=cust.payment_terms_days,
        opening_balance=cust.opening_balance,
        notes=cust.notes,
        status=cust.status,
        created_at=cust.created_at,
        updated_at=cust.updated_at,
        outstanding_balance=_compute_customer_balance(session, cust),
        duplicate_warnings=warnings or [],
        addresses=[AddressOut.model_validate(a) for a in addrs],
    )


def create_customer(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: CustomerCreate,
) -> CustomerOut:
    code = (
        payload.customer_code.strip().upper()
        if payload.customer_code
        else next_document_number(
            session, tenant_id=tenant_id, doc_type="customer", prefix="CUS", pad=4
        )
    )
    dup_code = session.execute(
        select(Customer.id).where(Customer.tenant_id == tenant_id, Customer.customer_code == code)
    ).scalar_one_or_none()
    if dup_code is not None:
        raise AppError(
            code="DUPLICATE_CUSTOMER_CODE",
            message=f"Customer code '{code}' already exists.",
            status_code=409,
        )

    # Duplicate detection warning (never auto-merges without authorization!)
    warnings: list[str] = []
    checks = []
    if payload.phone:
        checks.append(Customer.phone == payload.phone.strip())
    if payload.email:
        checks.append(Customer.email == str(payload.email).lower())
    if checks:
        possible = (
            session.execute(
                select(Customer.customer_code).where(Customer.tenant_id == tenant_id, or_(*checks))
            )
            .scalars()
            .all()
        )
        if possible:
            warnings.append(
                f"Potential duplicate customer(s) sharing phone/email: {', '.join(possible)}"
            )

    cust = Customer(
        tenant_id=tenant_id,
        customer_code=code,
        customer_type=payload.customer_type,
        full_name=payload.full_name.strip(),
        contact_person=payload.contact_person,
        email=str(payload.email).lower() if payload.email else None,
        phone=payload.phone.strip() if payload.phone else None,
        alternate_phone=payload.alternate_phone,
        country=payload.country,
        province=payload.province,
        district=payload.district,
        municipality=payload.municipality,
        tax_identifier=payload.tax_identifier,
        credit_limit=round_money(payload.credit_limit),
        payment_terms_days=payload.payment_terms_days,
        opening_balance=round_money(payload.opening_balance),
        notes=payload.notes,
        status="active",
    )
    session.add(cust)
    session.flush()
    for addr in payload.addresses:
        session.add(
            CustomerAddress(
                tenant_id=tenant_id,
                customer_id=cust.id,
                address_type=addr.address_type,
                street_address=addr.street_address,
                city=addr.city,
                postal_code=addr.postal_code,
                country=addr.country,
            )
        )
    session.flush()
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="customer.created",
        resource_type="customer",
        resource_id=str(cust.id),
    )
    out = _build_customer_out(session, cust, warnings=warnings)
    session.commit()
    return out


def list_customers(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    search: str | None = None,
    status_filter: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[CustomerOut], int]:
    stmt = select(Customer).where(Customer.tenant_id == tenant_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.full_name.ilike(term),
                Customer.customer_code.ilike(term),
                Customer.phone.ilike(term),
                Customer.email.ilike(term),
                Customer.tax_identifier.ilike(term),
            )
        )
    if status_filter:
        stmt = stmt.where(Customer.status == status_filter)
    total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(Customer.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return [_build_customer_out(session, c) for c in rows], total


def get_customer(session: Session, tenant_id: uuid.UUID, customer_id: uuid.UUID) -> CustomerOut:
    cust = session.get(Customer, customer_id)
    if cust is None or cust.tenant_id != tenant_id:
        raise AppError(code="CUSTOMER_NOT_FOUND", message="Customer not found.", status_code=404)
    return _build_customer_out(session, cust)


def update_customer(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: CustomerUpdate,
) -> CustomerOut:
    cust = session.get(Customer, customer_id)
    if cust is None or cust.tenant_id != tenant_id:
        raise AppError(code="CUSTOMER_NOT_FOUND", message="Customer not found.", status_code=404)
    for f in (
        "customer_type",
        "full_name",
        "contact_person",
        "phone",
        "alternate_phone",
        "country",
        "province",
        "district",
        "municipality",
        "tax_identifier",
        "payment_terms_days",
        "notes",
        "status",
    ):
        val = getattr(payload, f)
        if val is not None:
            setattr(cust, f, val)
    if payload.email is not None:
        cust.email = str(payload.email).lower()
    if payload.credit_limit is not None:
        cust.credit_limit = round_money(payload.credit_limit)
    session.flush()
    out = _build_customer_out(session, cust)
    session.commit()
    return out


def export_customers_csv(session: Session, tenant_id: uuid.UUID) -> bytes:
    customers, _ = list_customers(session, tenant_id=tenant_id, page=1, page_size=5000)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "customer_code",
            "customer_type",
            "full_name",
            "email",
            "phone",
            "tax_identifier",
            "credit_limit",
            "outstanding_balance",
            "status",
        ]
    )
    for c in customers:
        w.writerow(
            [
                c.customer_code,
                c.customer_type,
                c.full_name,
                c.email or "",
                c.phone or "",
                c.tax_identifier or "",
                str(c.credit_limit),
                str(c.outstanding_balance),
                c.status,
            ]
        )
    return buf.getvalue().encode("utf-8")


# ---------------------------------------------------------------------------
# Suppliers
# ---------------------------------------------------------------------------


def _build_supplier_out(session: Session, supp: Supplier) -> SupplierOut:
    return SupplierOut(
        id=supp.id,
        supplier_code=supp.supplier_code,
        business_name=supp.business_name,
        contact_person=supp.contact_person,
        email=supp.email,
        phone=supp.phone,
        address=supp.address,
        country=supp.country,
        tax_identifier=supp.tax_identifier,
        payment_terms_days=supp.payment_terms_days,
        opening_balance=supp.opening_balance,
        notes=supp.notes,
        status=supp.status,
        created_at=supp.created_at,
        updated_at=supp.updated_at,
        outstanding_payable=_compute_supplier_payable(session, supp),
    )


def create_supplier(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: SupplierCreate,
) -> SupplierOut:
    code = (
        payload.supplier_code.strip().upper()
        if payload.supplier_code
        else next_document_number(
            session, tenant_id=tenant_id, doc_type="supplier", prefix="SUP", pad=4
        )
    )
    dup = session.execute(
        select(Supplier.id).where(Supplier.tenant_id == tenant_id, Supplier.supplier_code == code)
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="DUPLICATE_SUPPLIER_CODE",
            message=f"Supplier code '{code}' already exists.",
            status_code=409,
        )
    supp = Supplier(
        tenant_id=tenant_id,
        supplier_code=code,
        business_name=payload.business_name.strip(),
        contact_person=payload.contact_person,
        email=str(payload.email).lower() if payload.email else None,
        phone=payload.phone.strip() if payload.phone else None,
        address=payload.address,
        country=payload.country,
        tax_identifier=payload.tax_identifier,
        payment_terms_days=payload.payment_terms_days,
        opening_balance=round_money(payload.opening_balance),
        notes=payload.notes,
        status="active",
    )
    session.add(supp)
    session.flush()
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="supplier.created",
        resource_type="supplier",
        resource_id=str(supp.id),
    )
    out = _build_supplier_out(session, supp)
    session.commit()
    return out


def list_suppliers(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[SupplierOut], int]:
    stmt = select(Supplier).where(Supplier.tenant_id == tenant_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Supplier.business_name.ilike(term),
                Supplier.supplier_code.ilike(term),
                Supplier.phone.ilike(term),
                Supplier.tax_identifier.ilike(term),
            )
        )
    total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(Supplier.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return [_build_supplier_out(session, s) for s in rows], total


def get_supplier(session: Session, tenant_id: uuid.UUID, supplier_id: uuid.UUID) -> SupplierOut:
    supp = session.get(Supplier, supplier_id)
    if supp is None or supp.tenant_id != tenant_id:
        raise AppError(code="SUPPLIER_NOT_FOUND", message="Supplier not found.", status_code=404)
    return _build_supplier_out(session, supp)


def update_supplier(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    supplier_id: uuid.UUID,
    payload: SupplierUpdate,
) -> SupplierOut:
    supp = session.get(Supplier, supplier_id)
    if supp is None or supp.tenant_id != tenant_id:
        raise AppError(code="SUPPLIER_NOT_FOUND", message="Supplier not found.", status_code=404)
    for f in (
        "business_name",
        "contact_person",
        "phone",
        "address",
        "country",
        "tax_identifier",
        "payment_terms_days",
        "notes",
        "status",
    ):
        val = getattr(payload, f)
        if val is not None:
            setattr(supp, f, val)
    if payload.email is not None:
        supp.email = str(payload.email).lower()
    session.flush()
    out = _build_supplier_out(session, supp)
    session.commit()
    return out
