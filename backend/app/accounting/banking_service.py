"""Bank & Cash accounts, transfers, CSV statement import & reconciliation engine."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounting.models import (
    BankAccount,
    BankReconciliation,
    BankTransaction,
    CashAccount,
    JournalEntry,
)
from app.accounting.schemas import (
    BankAccountCreate,
    BankReconciliationCreate,
    BankReconciliationMatchRequest,
    BankTransactionCreate,
    BankTransferCreate,
    CashAccountCreate,
    JournalEntryCreate,
    JournalLineIn,
)
from app.accounting.service import (
    create_journal_internal,
    get_account_by_code,
    log_accounting_audit,
)
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money


def create_bank_account(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: BankAccountCreate,
) -> BankAccount:
    code = payload.account_code.strip().upper()
    dup = session.execute(
        select(BankAccount.id).where(
            BankAccount.tenant_id == tenant_id, BankAccount.account_code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="BANK_ACCOUNT_EXISTS", message="Bank account code exists.", status_code=409
        )
    coa_id = payload.coa_account_id or get_account_by_code(session, tenant_id, "1010").id
    opening = round_money(payload.opening_balance)
    bank = BankAccount(
        tenant_id=tenant_id,
        account_code=code,
        bank_name=payload.bank_name.strip(),
        account_name=payload.account_name.strip(),
        account_number_masked=payload.account_number_masked,
        currency=payload.currency.upper(),
        coa_account_id=coa_id,
        opening_balance=opening,
        current_balance=opening,
        is_active=True,
    )
    session.add(bank)
    session.flush()
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="bank_account.created",
        resource_type="bank_account",
        resource_id=str(bank.id),
        details={"code": bank.account_code, "bank": bank.bank_name},
    )
    session.refresh(bank)
    session.commit()
    return bank


def list_bank_accounts(session: Session, tenant_id: uuid.UUID) -> list[BankAccount]:
    return list(
        session.execute(
            select(BankAccount)
            .where(BankAccount.tenant_id == tenant_id)
            .order_by(BankAccount.account_code.asc())
        )
        .scalars()
        .all()
    )


def create_cash_account(
    session: Session, *, tenant_id: uuid.UUID, payload: CashAccountCreate
) -> CashAccount:
    code = payload.account_code.strip().upper()
    dup = session.execute(
        select(CashAccount.id).where(
            CashAccount.tenant_id == tenant_id, CashAccount.account_code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="CASH_ACCOUNT_EXISTS", message="Cash account code exists.", status_code=409
        )
    coa_id = payload.coa_account_id or get_account_by_code(session, tenant_id, "1000").id
    opening = round_money(payload.opening_balance)
    cash = CashAccount(
        tenant_id=tenant_id,
        account_code=code,
        name=payload.name.strip(),
        currency=payload.currency.upper(),
        coa_account_id=coa_id,
        opening_balance=opening,
        current_balance=opening,
        is_active=True,
    )
    session.add(cash)
    session.flush()
    session.refresh(cash)
    session.commit()
    return cash


def list_cash_accounts(session: Session, tenant_id: uuid.UUID) -> list[CashAccount]:
    return list(
        session.execute(
            select(CashAccount)
            .where(CashAccount.tenant_id == tenant_id)
            .order_by(CashAccount.account_code.asc())
        )
        .scalars()
        .all()
    )


def record_bank_transaction(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    bank_account_id: uuid.UUID,
    payload: BankTransactionCreate,
) -> BankTransaction:
    bank = session.execute(
        select(BankAccount)
        .where(BankAccount.id == bank_account_id, BankAccount.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if bank is None:
        raise AppError(
            code="BANK_ACCOUNT_NOT_FOUND", message="Bank account not found.", status_code=404
        )
    amt = round_money(payload.amount)
    tx_date = payload.tx_date or date.today()
    delta = amt if payload.tx_type == "deposit" else -amt
    bank.current_balance = round_money(bank.current_balance + delta)

    je_id: uuid.UUID | None = None
    if payload.contra_account_id is not None:
        bank_coa = bank.coa_account_id or get_account_by_code(session, tenant_id, "1010").id
        if payload.tx_type == "deposit":
            lines = [
                JournalLineIn(account_id=bank_coa, debit=amt, description=payload.description),
                JournalLineIn(
                    account_id=payload.contra_account_id,
                    credit=amt,
                    description=payload.description,
                ),
            ]
        else:
            lines = [
                JournalLineIn(
                    account_id=payload.contra_account_id, debit=amt, description=payload.description
                ),
                JournalLineIn(account_id=bank_coa, credit=amt, description=payload.description),
            ]
        je = create_journal_internal(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=JournalEntryCreate(
                entry_date=tx_date,
                reference_number=payload.reference,
                description=payload.description,
                source_module="banking",
                post_immediately=True,
                lines=lines,
            ),
        )
        je_id = je.id

    tx = BankTransaction(
        tenant_id=tenant_id,
        bank_account_id=bank.id,
        tx_date=tx_date,
        description=payload.description.strip(),
        reference=payload.reference,
        tx_type=payload.tx_type,
        amount=amt,
        is_reconciled=False,
        matched_journal_id=je_id,
    )
    session.add(tx)
    session.flush()
    session.refresh(tx)
    session.commit()
    return tx


def transfer_between_banks(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: BankTransferCreate,
) -> tuple[BankTransaction, BankTransaction]:
    if payload.from_bank_account_id == payload.to_bank_account_id:
        raise AppError(
            code="SAME_BANK_TRANSFER",
            message="Source and destination bank accounts must differ.",
            status_code=400,
        )
    ids = sorted([payload.from_bank_account_id, payload.to_bank_account_id])
    locked = {
        b.id: b
        for b in session.execute(
            select(BankAccount)
            .where(BankAccount.id.in_(ids), BankAccount.tenant_id == tenant_id)
            .with_for_update()
        )
        .scalars()
        .all()
    }
    src = locked.get(payload.from_bank_account_id)
    dst = locked.get(payload.to_bank_account_id)
    if src is None or dst is None:
        raise AppError(
            code="BANK_ACCOUNT_NOT_FOUND", message="Bank account not found.", status_code=404
        )

    amt = round_money(payload.amount)
    tx_date = payload.tx_date or date.today()
    src.current_balance = round_money(src.current_balance - amt)
    dst.current_balance = round_money(dst.current_balance + amt)

    tx_out = BankTransaction(
        tenant_id=tenant_id,
        bank_account_id=src.id,
        tx_date=tx_date,
        description=payload.description,
        reference=payload.reference,
        tx_type="transfer_out",
        amount=amt,
    )
    tx_in = BankTransaction(
        tenant_id=tenant_id,
        bank_account_id=dst.id,
        tx_date=tx_date,
        description=payload.description,
        reference=payload.reference,
        tx_type="transfer_in",
        amount=amt,
    )
    session.add_all([tx_out, tx_in])
    session.flush()
    session.refresh(tx_out)
    session.refresh(tx_in)
    session.commit()
    return tx_out, tx_in


def list_bank_transactions(
    session: Session, *, tenant_id: uuid.UUID, bank_account_id: uuid.UUID | None = None
) -> list[BankTransaction]:
    stmt = select(BankTransaction).where(BankTransaction.tenant_id == tenant_id)
    if bank_account_id:
        stmt = stmt.where(BankTransaction.bank_account_id == bank_account_id)
    return list(
        session.execute(
            stmt.order_by(BankTransaction.tx_date.desc(), BankTransaction.created_at.desc())
        )
        .scalars()
        .all()
    )


def _parse_csv_statement(csv_content: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(csv_content.strip()))
    parsed: list[dict[str, str]] = []
    for row in reader:
        norm = {str(k).strip().lower(): str(v).strip() for k, v in row.items() if k is not None}
        if not norm.get("amount"):
            continue
        parsed.append(norm)
    return parsed


def create_bank_reconciliation(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: BankReconciliationCreate,
) -> BankReconciliation:
    """Import optional CSV/JSON statement lines, auto-match by exact amount/reference & persist."""
    bank = session.get(BankAccount, payload.bank_account_id)
    if bank is None or bank.tenant_id != tenant_id:
        raise AppError(
            code="BANK_ACCOUNT_NOT_FOUND", message="Bank account not found.", status_code=404
        )

    book_bal = round_money(bank.current_balance)
    stmt_bal = round_money(payload.statement_ending_balance)
    diff = round_money(stmt_bal - book_bal)

    rec = BankReconciliation(
        tenant_id=tenant_id,
        bank_account_id=bank.id,
        statement_date=payload.statement_date,
        statement_ending_balance=stmt_bal,
        book_balance=book_bal,
        difference=diff,
        matched_count=0,
        unmatched_count=0,
        status="in_progress",
    )
    session.add(rec)
    session.flush()

    raw_lines = list(payload.statement_lines)
    if payload.csv_content:
        raw_lines.extend(_parse_csv_statement(payload.csv_content))

    # Load unreconciled ERP bank transactions for exact amount/ref matching
    existing_txs = list(
        session.execute(
            select(BankTransaction).where(
                BankTransaction.tenant_id == tenant_id,
                BankTransaction.bank_account_id == bank.id,
                BankTransaction.is_reconciled.is_(False),
            )
        )
        .scalars()
        .all()
    )
    used_ids: set[uuid.UUID] = set()
    matched = 0
    unmatched = 0

    for line in raw_lines:
        try:
            amt = abs(round_money(Decimal(str(line.get("amount", "0")))))
        except (InvalidOperation, ValueError):
            continue
        if amt <= ZERO:
            continue
        ref = str(line.get("reference") or "").strip() or None
        desc = str(line.get("description") or "Imported bank line")[:300]
        raw_date = line.get("date") or line.get("tx_date")
        try:
            tx_d = date.fromisoformat(str(raw_date)) if raw_date else payload.statement_date
        except ValueError:
            tx_d = payload.statement_date

        match_tx = next(
            (
                t
                for t in existing_txs
                if t.id not in used_ids
                and round_money(t.amount) == amt
                and (ref is None or t.reference == ref)
            ),
            None,
        )
        if match_tx is not None:
            used_ids.add(match_tx.id)
            match_tx.is_reconciled = True
            match_tx.reconciliation_id = rec.id
            matched += 1
        else:
            session.add(
                BankTransaction(
                    tenant_id=tenant_id,
                    bank_account_id=bank.id,
                    tx_date=tx_d,
                    description=desc,
                    reference=ref,
                    tx_type="statement_import",
                    amount=amt,
                    is_reconciled=False,
                    reconciliation_id=rec.id,
                )
            )
            unmatched += 1

    rec.matched_count = matched
    rec.unmatched_count = unmatched
    if diff == ZERO and unmatched == 0 and raw_lines:
        rec.status = "completed"
        rec.completed_by = actor_user_id
        rec.completed_at = datetime.now(tz=UTC)

    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="bank_reconciliation.created",
        resource_type="bank_reconciliation",
        resource_id=str(rec.id),
        details={"matched": matched, "unmatched": unmatched, "difference": str(diff)},
    )
    session.refresh(rec)
    session.commit()
    return rec


def match_reconciliation_transaction(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    reconciliation_id: uuid.UUID,
    payload: BankReconciliationMatchRequest,
) -> BankTransaction:
    rec = session.get(BankReconciliation, reconciliation_id)
    if rec is None or rec.tenant_id != tenant_id:
        raise AppError(
            code="RECONCILIATION_NOT_FOUND", message="Reconciliation not found.", status_code=404
        )
    tx = session.get(BankTransaction, payload.transaction_id)
    if tx is None or tx.tenant_id != tenant_id:
        raise AppError(
            code="BANK_TX_NOT_FOUND", message="Bank transaction not found.", status_code=404
        )
    if payload.journal_entry_id is not None:
        je = session.get(JournalEntry, payload.journal_entry_id)
        if je is None or je.tenant_id != tenant_id:
            raise AppError(
                code="JOURNAL_NOT_FOUND", message="Journal entry not found.", status_code=404
            )
        tx.matched_journal_id = je.id
    if payload.mark_reconciled and not tx.is_reconciled:
        tx.is_reconciled = True
        tx.reconciliation_id = rec.id
        rec.matched_count += 1
        rec.unmatched_count = max(0, rec.unmatched_count - 1)
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="bank_reconciliation.matched",
        resource_type="bank_transaction",
        resource_id=str(tx.id),
        details={"reconciliation_id": str(rec.id)},
    )
    session.refresh(tx)
    session.commit()
    return tx


def list_bank_reconciliations(session: Session, tenant_id: uuid.UUID) -> list[BankReconciliation]:
    return list(
        session.execute(
            select(BankReconciliation)
            .where(BankReconciliation.tenant_id == tenant_id)
            .order_by(
                BankReconciliation.statement_date.desc(), BankReconciliation.created_at.desc()
            )
        )
        .scalars()
        .all()
    )
