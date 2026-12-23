"""Accounts Receivable & Accounts Payable services with atomic allocation and GL posting."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounting.models import (
    BankAccount,
    BankTransaction,
    CashAccount,
    CustomerPayment,
    PaymentAllocation,
    SupplierBill,
    SupplierPayment,
)
from app.accounting.schemas import (
    CustomerPaymentCreate,
    JournalEntryCreate,
    JournalLineIn,
    SupplierBillCreate,
    SupplierPaymentCreate,
)
from app.accounting.service import (
    create_journal_internal,
    get_account_by_code,
    log_accounting_audit,
    reverse_journal_entry,
)
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.core.sequences import next_document_number
from app.crm.models import Customer, Supplier
from app.invoicing.models import CustomerInvoice
from app.purchases.models import PurchaseDocument
from app.sales.models import SalesDocument


def _aging_bucket(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "1_30"
    if days_overdue <= 60:
        return "31_60"
    if days_overdue <= 90:
        return "61_90"
    return "over_90"


def _resolve_cash_or_bank_coa(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    bank_account_id: uuid.UUID | None,
    cash_account_id: uuid.UUID | None,
    amount_delta: Decimal,
    tx_date: date,
    description: str,
    reference: str | None,
) -> uuid.UUID:
    """Resolve debit/credit GL account for cash/bank and atomically adjust balance."""
    if bank_account_id is not None:
        bank = session.execute(
            select(BankAccount)
            .where(BankAccount.id == bank_account_id, BankAccount.tenant_id == tenant_id)
            .with_for_update()
        ).scalar_one_or_none()
        if bank is None:
            raise AppError(
                code="BANK_ACCOUNT_NOT_FOUND", message="Bank account not found.", status_code=404
            )
        bank.current_balance = round_money(bank.current_balance + amount_delta)
        session.add(
            BankTransaction(
                tenant_id=tenant_id,
                bank_account_id=bank.id,
                tx_date=tx_date,
                description=description[:300],
                reference=reference,
                tx_type="deposit" if amount_delta >= ZERO else "withdrawal",
                amount=abs(round_money(amount_delta)),
                is_reconciled=False,
            )
        )
        return bank.coa_account_id or get_account_by_code(session, tenant_id, "1010").id

    if cash_account_id is not None:
        cash = session.execute(
            select(CashAccount)
            .where(CashAccount.id == cash_account_id, CashAccount.tenant_id == tenant_id)
            .with_for_update()
        ).scalar_one_or_none()
        if cash is None:
            raise AppError(
                code="CASH_ACCOUNT_NOT_FOUND", message="Cash account not found.", status_code=404
            )
        cash.current_balance = round_money(cash.current_balance + amount_delta)
        return cash.coa_account_id or get_account_by_code(session, tenant_id, "1000").id

    return get_account_by_code(session, tenant_id, "1000").id


# ---------------------------------------------------------------------------
# Accounts Receivable
# ---------------------------------------------------------------------------


def list_receivables(session: Session, tenant_id: uuid.UUID) -> list[dict[str, Any]]:
    invs = session.execute(
        select(CustomerInvoice, Customer.full_name)
        .join(Customer, Customer.id == CustomerInvoice.customer_id)
        .where(
            CustomerInvoice.tenant_id == tenant_id,
            CustomerInvoice.status.in_(("issued", "partially_paid")),
            CustomerInvoice.balance_due > ZERO,
        )
        .order_by(CustomerInvoice.due_date.asc())
    ).all()
    today = date.today()
    out: list[dict[str, Any]] = []
    for inv, cust_name in invs:
        days_over = max(0, (today - inv.due_date).days)
        out.append(
            {
                "id": str(inv.id),
                "source_type": "customer_invoice",
                "document_number": inv.invoice_number,
                "customer_id": str(inv.customer_id),
                "customer_name": cust_name,
                "issue_date": inv.issue_date.isoformat(),
                "due_date": inv.due_date.isoformat(),
                "grand_total": str(inv.grand_total),
                "paid_amount": str(inv.paid_amount),
                "balance_due": str(inv.balance_due),
                "days_overdue": days_over,
                "status": inv.status,
            }
        )
    return out


def get_receivables_aging(
    session: Session, tenant_id: uuid.UUID, *, as_of: date | None = None
) -> dict[str, Any]:
    ref_date = as_of or date.today()
    buckets: dict[str, Decimal] = {
        "current": ZERO,
        "1_30": ZERO,
        "31_60": ZERO,
        "61_90": ZERO,
        "over_90": ZERO,
    }
    by_customer: dict[str, dict[str, Any]] = {}

    rows = session.execute(
        select(CustomerInvoice, Customer.full_name)
        .join(Customer, Customer.id == CustomerInvoice.customer_id)
        .where(
            CustomerInvoice.tenant_id == tenant_id,
            CustomerInvoice.status.in_(("issued", "partially_paid")),
            CustomerInvoice.balance_due > ZERO,
        )
    ).all()
    for inv, cname in rows:
        days_over = (ref_date - inv.due_date).days
        b = _aging_bucket(days_over)
        bal = round_money(inv.balance_due)
        buckets[b] += bal
        cid = str(inv.customer_id)
        if cid not in by_customer:
            by_customer[cid] = {
                "customer_id": cid,
                "customer_name": cname,
                "current": ZERO,
                "1_30": ZERO,
                "31_60": ZERO,
                "61_90": ZERO,
                "over_90": ZERO,
                "total": ZERO,
            }
        by_customer[cid][b] += bal
        by_customer[cid]["total"] += bal

    # Also include confirmed unpaid Phase 5 sales_documents without linked CustomerInvoice
    linked_sale_ids = set(
        session.execute(
            select(CustomerInvoice.sales_document_id).where(
                CustomerInvoice.tenant_id == tenant_id,
                CustomerInvoice.sales_document_id.is_not(None),
            )
        )
        .scalars()
        .all()
    )
    sales_rows = session.execute(
        select(SalesDocument, Customer.full_name)
        .join(Customer, Customer.id == SalesDocument.customer_id)
        .where(
            SalesDocument.tenant_id == tenant_id,
            SalesDocument.status.in_(("confirmed", "partially_paid")),
            SalesDocument.balance_due > ZERO,
        )
    ).all()
    for sd, cname in sales_rows:
        if sd.id in linked_sale_ids:
            continue
        days_over = (ref_date - sd.document_date).days
        b = _aging_bucket(days_over)
        bal = round_money(sd.balance_due)
        buckets[b] += bal
        cid = str(sd.customer_id)
        if cid not in by_customer:
            by_customer[cid] = {
                "customer_id": cid,
                "customer_name": cname,
                "current": ZERO,
                "1_30": ZERO,
                "31_60": ZERO,
                "61_90": ZERO,
                "over_90": ZERO,
                "total": ZERO,
            }
        by_customer[cid][b] += bal
        by_customer[cid]["total"] += bal

    total = round_money(sum(buckets.values(), ZERO))
    customers_out = [
        {k: (str(round_money(v)) if isinstance(v, Decimal) else v) for k, v in rec.items()}
        for rec in by_customer.values()
    ]
    return {
        "as_of": ref_date.isoformat(),
        "total_receivable": str(total),
        "buckets": {k: str(round_money(v)) for k, v in buckets.items()},
        "customers": customers_out,
    }


def record_customer_payment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: CustomerPaymentCreate,
) -> CustomerPayment:
    if payload.idempotency_key:
        existing = session.execute(
            select(CustomerPayment).where(
                CustomerPayment.tenant_id == tenant_id,
                CustomerPayment.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

    cust = session.get(Customer, payload.customer_id)
    if cust is None or cust.tenant_id != tenant_id:
        raise AppError(code="CUSTOMER_NOT_FOUND", message="Customer not found.", status_code=404)

    pay_amt = round_money(payload.amount)
    pay_date = payload.payment_date or date.today()
    pay_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="cust_payment", prefix="RCPT"
    )

    allocated_total = round_money(sum((round_money(a.amount) for a in payload.allocations), ZERO))
    if allocated_total > pay_amt:
        raise AppError(
            code="ALLOCATION_EXCEEDS_PAYMENT",
            message=f"Total allocations ({allocated_total}) exceed payment amount ({pay_amt}).",
            status_code=400,
        )
    if not payload.allocations and not payload.allow_advance:
        # Allow if customer has open balance or advance enabled
        pass
    unallocated = round_money(pay_amt - allocated_total)
    if unallocated > ZERO and payload.allocations and not payload.allow_advance:
        raise AppError(
            code="UNALLOCATED_REMAINDER",
            message="Enable allow_advance to keep unallocated customer credit.",
            status_code=400,
        )

    payment = CustomerPayment(
        tenant_id=tenant_id,
        payment_number=pay_num,
        customer_id=cust.id,
        bank_account_id=payload.bank_account_id,
        cash_account_id=payload.cash_account_id,
        payment_date=pay_date,
        amount=pay_amt,
        unallocated_amount=unallocated,
        payment_method=payload.payment_method,
        reference=payload.reference,
        status="posted",
        idempotency_key=payload.idempotency_key,
        recorded_by=actor_user_id,
    )
    session.add(payment)
    session.flush()

    for alloc in payload.allocations:
        amt = round_money(alloc.amount)
        if alloc.target_type == "customer_invoice":
            inv = session.execute(
                select(CustomerInvoice)
                .where(
                    CustomerInvoice.id == alloc.target_id,
                    CustomerInvoice.tenant_id == tenant_id,
                    CustomerInvoice.customer_id == cust.id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if inv is None:
                raise AppError(
                    code="INVOICE_NOT_FOUND", message="Customer invoice not found.", status_code=404
                )
            if inv.status in ("draft", "cancelled"):
                raise AppError(
                    code="INVOICE_NOT_PAYABLE",
                    message=f"Cannot allocate payment to invoice in status '{inv.status}'.",
                    status_code=409,
                )
            if amt > inv.balance_due:
                raise AppError(
                    code="OVERPAYMENT_REJECTED",
                    message=f"Allocation {amt} exceeds invoice balance due {inv.balance_due}.",
                    status_code=400,
                )
            inv.paid_amount = round_money(inv.paid_amount + amt)
            inv.balance_due = round_money(inv.grand_total - inv.paid_amount)
            inv.status = "paid" if inv.balance_due <= ZERO else "partially_paid"
        elif alloc.target_type == "sales_document":
            sd = session.execute(
                select(SalesDocument)
                .where(
                    SalesDocument.id == alloc.target_id,
                    SalesDocument.tenant_id == tenant_id,
                    SalesDocument.customer_id == cust.id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if sd is None:
                raise AppError(
                    code="SALE_NOT_FOUND", message="Sales document not found.", status_code=404
                )
            if amt > sd.balance_due:
                raise AppError(
                    code="OVERPAYMENT_REJECTED",
                    message=f"Allocation {amt} exceeds sales balance due {sd.balance_due}.",
                    status_code=400,
                )
            sd.paid_amount = round_money(sd.paid_amount + amt)
            sd.balance_due = round_money(sd.grand_total - sd.paid_amount)
            sd.status = "paid" if sd.balance_due <= ZERO else "partially_paid"
        else:
            raise AppError(
                code="INVALID_ALLOCATION_TARGET",
                message="Customer payment can allocate to customer_invoice or sales_document.",
                status_code=400,
            )
        session.add(
            PaymentAllocation(
                tenant_id=tenant_id,
                payment_type="customer",
                payment_id=payment.id,
                target_type=alloc.target_type,
                target_id=alloc.target_id,
                allocated_amount=amt,
            )
        )

    dr_coa_id = _resolve_cash_or_bank_coa(
        session,
        tenant_id=tenant_id,
        bank_account_id=payload.bank_account_id,
        cash_account_id=payload.cash_account_id,
        amount_delta=pay_amt,
        tx_date=pay_date,
        description=f"Customer receipt {pay_num} ({cust.full_name})",
        reference=payload.reference or pay_num,
    )
    ar_coa_id = get_account_by_code(session, tenant_id, "1100").id
    je = create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=pay_date,
            reference_number=pay_num,
            description=f"Customer payment {pay_num} from {cust.full_name}",
            source_module="customer_payment",
            source_id=str(payment.id),
            idempotency_key=f"cust-pay:{payment.id}",
            post_immediately=True,
            lines=[
                JournalLineIn(
                    account_id=dr_coa_id,
                    debit=pay_amt,
                    description=f"Receipt {pay_num}",
                    customer_id=cust.id,
                ),
                JournalLineIn(
                    account_id=ar_coa_id,
                    credit=pay_amt,
                    description=f"AR settlement {pay_num}",
                    customer_id=cust.id,
                ),
            ],
        ),
    )
    payment.journal_entry_id = je.id
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="customer_payment.posted",
        resource_type="customer_payment",
        resource_id=str(payment.id),
        details={"payment_number": pay_num, "amount": str(pay_amt)},
    )
    session.refresh(payment)
    session.commit()
    return payment


def list_customer_payments(session: Session, tenant_id: uuid.UUID) -> list[CustomerPayment]:
    return list(
        session.execute(
            select(CustomerPayment)
            .where(CustomerPayment.tenant_id == tenant_id)
            .order_by(CustomerPayment.payment_date.desc(), CustomerPayment.created_at.desc())
        )
        .scalars()
        .all()
    )


def reverse_customer_payment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payment_id: uuid.UUID,
) -> CustomerPayment:
    pay = session.execute(
        select(CustomerPayment)
        .where(CustomerPayment.id == payment_id, CustomerPayment.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if pay is None:
        raise AppError(code="PAYMENT_NOT_FOUND", message="Payment not found.", status_code=404)
    if pay.status == "reversed":
        return pay
    allocs = (
        session.execute(
            select(PaymentAllocation).where(
                PaymentAllocation.tenant_id == tenant_id,
                PaymentAllocation.payment_type == "customer",
                PaymentAllocation.payment_id == pay.id,
            )
        )
        .scalars()
        .all()
    )
    for alloc in allocs:
        if alloc.target_type == "customer_invoice":
            inv = session.get(CustomerInvoice, alloc.target_id)
            if inv is not None:
                inv.paid_amount = round_money(max(ZERO, inv.paid_amount - alloc.allocated_amount))
                inv.balance_due = round_money(inv.grand_total - inv.paid_amount)
                inv.status = "issued" if inv.paid_amount <= ZERO else "partially_paid"
    pay.status = "reversed"
    if pay.journal_entry_id is not None:
        reverse_journal_entry(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            journal_id=pay.journal_entry_id,
            reason=f"Refund/reversal of {pay.payment_number}",
        )
    else:
        session.flush()
    session.refresh(pay)
    session.commit()
    return pay


# ---------------------------------------------------------------------------
# Accounts Payable
# ---------------------------------------------------------------------------


def create_supplier_bill(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: SupplierBillCreate,
) -> SupplierBill:
    supp = session.get(Supplier, payload.supplier_id)
    if supp is None or supp.tenant_id != tenant_id:
        raise AppError(code="SUPPLIER_NOT_FOUND", message="Supplier not found.", status_code=404)
    sub = round_money(payload.subtotal)
    tax = round_money(payload.tax_total)
    grand = round_money(sub + tax)
    bill_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="supplier_bill", prefix="BILL"
    )
    bdate = payload.bill_date or date.today()
    bill = SupplierBill(
        tenant_id=tenant_id,
        bill_number=bill_num,
        supplier_id=supp.id,
        purchase_document_id=payload.purchase_document_id,
        bill_date=bdate,
        due_date=payload.due_date or bdate,
        subtotal=sub,
        tax_total=tax,
        grand_total=grand,
        paid_amount=ZERO,
        balance_due=grand,
        status="draft",
    )
    session.add(bill)
    session.flush()
    if payload.post_immediately:
        lines: list[JournalLineIn] = [
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, payload.expense_account_code).id,
                debit=sub,
                description=f"Supplier bill {bill_num}",
                supplier_id=supp.id,
            )
        ]
        if tax > ZERO:
            lines.append(
                JournalLineIn(
                    account_id=get_account_by_code(session, tenant_id, "1300").id,
                    debit=tax,
                    description=f"Input VAT on {bill_num}",
                    supplier_id=supp.id,
                )
            )
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "2000").id,
                credit=grand,
                description=f"AP {bill_num} — {supp.business_name}",
                supplier_id=supp.id,
            )
        )
        je = create_journal_internal(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=JournalEntryCreate(
                entry_date=bdate,
                reference_number=bill_num,
                description=f"Supplier bill {bill_num}",
                source_module="supplier_bill",
                source_id=str(bill.id),
                idempotency_key=f"bill:{bill.id}",
                post_immediately=True,
                lines=lines,
            ),
        )
        bill.journal_entry_id = je.id
        bill.status = "posted"
    session.refresh(bill)
    session.commit()
    return bill


def list_payables(session: Session, tenant_id: uuid.UUID) -> list[dict[str, Any]]:
    bills = session.execute(
        select(SupplierBill, Supplier.business_name)
        .join(Supplier, Supplier.id == SupplierBill.supplier_id)
        .where(
            SupplierBill.tenant_id == tenant_id,
            SupplierBill.status.in_(("posted", "partially_paid")),
            SupplierBill.balance_due > ZERO,
        )
        .order_by(SupplierBill.due_date.asc())
    ).all()
    today = date.today()
    out: list[dict[str, Any]] = []
    for bill, sname in bills:
        due = bill.due_date or bill.bill_date
        days_over = max(0, (today - due).days)
        out.append(
            {
                "id": str(bill.id),
                "source_type": "supplier_bill",
                "document_number": bill.bill_number,
                "supplier_id": str(bill.supplier_id),
                "supplier_name": sname,
                "bill_date": bill.bill_date.isoformat(),
                "due_date": due.isoformat(),
                "grand_total": str(bill.grand_total),
                "paid_amount": str(bill.paid_amount),
                "balance_due": str(bill.balance_due),
                "days_overdue": days_over,
                "status": bill.status,
            }
        )
    return out


def get_payables_aging(
    session: Session, tenant_id: uuid.UUID, *, as_of: date | None = None
) -> dict[str, Any]:
    ref_date = as_of or date.today()
    buckets: dict[str, Decimal] = {
        "current": ZERO,
        "1_30": ZERO,
        "31_60": ZERO,
        "61_90": ZERO,
        "over_90": ZERO,
    }
    by_supplier: dict[str, dict[str, Any]] = {}

    rows = session.execute(
        select(SupplierBill, Supplier.business_name)
        .join(Supplier, Supplier.id == SupplierBill.supplier_id)
        .where(
            SupplierBill.tenant_id == tenant_id,
            SupplierBill.status.in_(("posted", "partially_paid")),
            SupplierBill.balance_due > ZERO,
        )
    ).all()
    for bill, sname in rows:
        due = bill.due_date or bill.bill_date
        b = _aging_bucket((ref_date - due).days)
        bal = round_money(bill.balance_due)
        buckets[b] += bal
        sid = str(bill.supplier_id)
        if sid not in by_supplier:
            by_supplier[sid] = {
                "supplier_id": sid,
                "supplier_name": sname,
                "current": ZERO,
                "1_30": ZERO,
                "31_60": ZERO,
                "61_90": ZERO,
                "over_90": ZERO,
                "total": ZERO,
            }
        by_supplier[sid][b] += bal
        by_supplier[sid]["total"] += bal

    # Also include unpaid Phase 5 purchase documents not yet billed
    linked_po_ids = set(
        session.execute(
            select(SupplierBill.purchase_document_id).where(
                SupplierBill.tenant_id == tenant_id,
                SupplierBill.purchase_document_id.is_not(None),
            )
        )
        .scalars()
        .all()
    )
    po_rows = session.execute(
        select(PurchaseDocument, Supplier.business_name)
        .join(Supplier, Supplier.id == PurchaseDocument.supplier_id)
        .where(
            PurchaseDocument.tenant_id == tenant_id,
            PurchaseDocument.status.in_(("confirmed", "partially_received", "received")),
            PurchaseDocument.balance_due > ZERO,
        )
    ).all()
    for pd, sname in po_rows:
        if pd.id in linked_po_ids:
            continue
        b = _aging_bucket((ref_date - pd.document_date).days)
        bal = round_money(pd.balance_due)
        buckets[b] += bal
        sid = str(pd.supplier_id)
        if sid not in by_supplier:
            by_supplier[sid] = {
                "supplier_id": sid,
                "supplier_name": sname,
                "current": ZERO,
                "1_30": ZERO,
                "31_60": ZERO,
                "61_90": ZERO,
                "over_90": ZERO,
                "total": ZERO,
            }
        by_supplier[sid][b] += bal
        by_supplier[sid]["total"] += bal

    total = round_money(sum(buckets.values(), ZERO))
    suppliers_out = [
        {k: (str(round_money(v)) if isinstance(v, Decimal) else v) for k, v in rec.items()}
        for rec in by_supplier.values()
    ]
    return {
        "as_of": ref_date.isoformat(),
        "total_payable": str(total),
        "buckets": {k: str(round_money(v)) for k, v in buckets.items()},
        "suppliers": suppliers_out,
    }


def record_supplier_payment(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: SupplierPaymentCreate,
) -> SupplierPayment:
    if payload.idempotency_key:
        existing = session.execute(
            select(SupplierPayment).where(
                SupplierPayment.tenant_id == tenant_id,
                SupplierPayment.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

    supp = session.get(Supplier, payload.supplier_id)
    if supp is None or supp.tenant_id != tenant_id:
        raise AppError(code="SUPPLIER_NOT_FOUND", message="Supplier not found.", status_code=404)

    pay_amt = round_money(payload.amount)
    pay_date = payload.payment_date or date.today()
    allocated_total = round_money(sum((round_money(a.amount) for a in payload.allocations), ZERO))
    if allocated_total > pay_amt:
        raise AppError(
            code="ALLOCATION_EXCEEDS_PAYMENT",
            message="Total allocations exceed payment amount.",
            status_code=400,
        )
    unallocated = round_money(pay_amt - allocated_total)
    if not payload.allocations and not payload.allow_advance:
        # Verify payment does not exceed total outstanding bills for supplier
        bill_due = Decimal(
            str(
                session.execute(
                    select(func.coalesce(func.sum(SupplierBill.balance_due), 0)).where(
                        SupplierBill.tenant_id == tenant_id,
                        SupplierBill.supplier_id == supp.id,
                        SupplierBill.status.in_(("posted", "partially_paid")),
                    )
                ).scalar_one()
            )
        )
        po_due = Decimal(
            str(
                session.execute(
                    select(func.coalesce(func.sum(PurchaseDocument.balance_due), 0)).where(
                        PurchaseDocument.tenant_id == tenant_id,
                        PurchaseDocument.supplier_id == supp.id,
                        PurchaseDocument.status != "cancelled",
                    )
                ).scalar_one()
            )
        )
        total_due = round_money(bill_due + po_due)
        if pay_amt > total_due:
            raise AppError(
                code="OVERPAYMENT_REJECTED",
                message=(
                    f"Payment {pay_amt} exceeds outstanding supplier payable {total_due}. "
                    "Enable allow_advance for advance payments."
                ),
                status_code=400,
            )

    pay_num = next_document_number(
        session, tenant_id=tenant_id, doc_type="supp_payment", prefix="PAY"
    )
    payment = SupplierPayment(
        tenant_id=tenant_id,
        payment_number=pay_num,
        supplier_id=supp.id,
        bank_account_id=payload.bank_account_id,
        cash_account_id=payload.cash_account_id,
        payment_date=pay_date,
        amount=pay_amt,
        unallocated_amount=unallocated,
        payment_method=payload.payment_method,
        reference=payload.reference,
        status="posted",
        idempotency_key=payload.idempotency_key,
        recorded_by=actor_user_id,
    )
    session.add(payment)
    session.flush()

    for alloc in payload.allocations:
        amt = round_money(alloc.amount)
        if alloc.target_type == "supplier_bill":
            bill = session.execute(
                select(SupplierBill)
                .where(
                    SupplierBill.id == alloc.target_id,
                    SupplierBill.tenant_id == tenant_id,
                    SupplierBill.supplier_id == supp.id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if bill is None:
                raise AppError(
                    code="BILL_NOT_FOUND", message="Supplier bill not found.", status_code=404
                )
            if amt > bill.balance_due:
                raise AppError(
                    code="OVERPAYMENT_REJECTED",
                    message=f"Allocation {amt} exceeds bill balance due {bill.balance_due}.",
                    status_code=400,
                )
            bill.paid_amount = round_money(bill.paid_amount + amt)
            bill.balance_due = round_money(bill.grand_total - bill.paid_amount)
            bill.status = "paid" if bill.balance_due <= ZERO else "partially_paid"
        elif alloc.target_type == "purchase_document":
            pd = session.execute(
                select(PurchaseDocument)
                .where(
                    PurchaseDocument.id == alloc.target_id,
                    PurchaseDocument.tenant_id == tenant_id,
                    PurchaseDocument.supplier_id == supp.id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if pd is None:
                raise AppError(
                    code="PURCHASE_NOT_FOUND",
                    message="Purchase document not found.",
                    status_code=404,
                )
            if amt > pd.balance_due:
                raise AppError(
                    code="OVERPAYMENT_REJECTED",
                    message=f"Allocation {amt} exceeds purchase balance due {pd.balance_due}.",
                    status_code=400,
                )
            pd.paid_amount = round_money(pd.paid_amount + amt)
            pd.balance_due = round_money(pd.grand_total - pd.paid_amount)
        else:
            raise AppError(
                code="INVALID_ALLOCATION_TARGET",
                message="Supplier payment can allocate to supplier_bill or purchase_document.",
                status_code=400,
            )
        session.add(
            PaymentAllocation(
                tenant_id=tenant_id,
                payment_type="supplier",
                payment_id=payment.id,
                target_type=alloc.target_type,
                target_id=alloc.target_id,
                allocated_amount=amt,
            )
        )

    cr_coa_id = _resolve_cash_or_bank_coa(
        session,
        tenant_id=tenant_id,
        bank_account_id=payload.bank_account_id,
        cash_account_id=payload.cash_account_id,
        amount_delta=-pay_amt,
        tx_date=pay_date,
        description=f"Supplier payment {pay_num} ({supp.business_name})",
        reference=payload.reference or pay_num,
    )
    ap_coa_id = get_account_by_code(session, tenant_id, "2000").id
    je = create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=pay_date,
            reference_number=pay_num,
            description=f"Supplier payment {pay_num} to {supp.business_name}",
            source_module="supplier_payment",
            source_id=str(payment.id),
            idempotency_key=f"supp-pay:{payment.id}",
            post_immediately=True,
            lines=[
                JournalLineIn(
                    account_id=ap_coa_id,
                    debit=pay_amt,
                    description=f"AP settlement {pay_num}",
                    supplier_id=supp.id,
                ),
                JournalLineIn(
                    account_id=cr_coa_id,
                    credit=pay_amt,
                    description=f"Disbursement {pay_num}",
                    supplier_id=supp.id,
                ),
            ],
        ),
    )
    payment.journal_entry_id = je.id
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="supplier_payment.posted",
        resource_type="supplier_payment",
        resource_id=str(payment.id),
        details={"payment_number": pay_num, "amount": str(pay_amt)},
    )
    session.refresh(payment)
    session.commit()
    return payment


def list_supplier_payments(session: Session, tenant_id: uuid.UUID) -> list[SupplierPayment]:
    return list(
        session.execute(
            select(SupplierPayment)
            .where(SupplierPayment.tenant_id == tenant_id)
            .order_by(SupplierPayment.payment_date.desc(), SupplierPayment.created_at.desc())
        )
        .scalars()
        .all()
    )
