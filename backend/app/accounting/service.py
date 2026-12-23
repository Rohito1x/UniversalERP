"""Centralized double-entry accounting engine, CoA, fiscal years & automated postings."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounting.models import (
    AccountBalance,
    AccountGroup,
    AccountingAuditLog,
    AccountingPeriod,
    ChartOfAccount,
    FinancialClosingRecord,
    FiscalYear,
    JournalEntry,
    JournalLine,
)
from app.accounting.schemas import (
    AccountCreate,
    AccountGroupCreate,
    AccountUpdate,
    FiscalYearCreate,
    JournalEntryCreate,
    JournalEntryOut,
    JournalLineIn,
    JournalLineOut,
)
from app.business.models import OutboxEvent
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.core.sequences import next_document_number

NORMAL_BALANCE_BY_TYPE: dict[str, str] = {
    "asset": "debit",
    "expense": "debit",
    "liability": "credit",
    "equity": "credit",
    "revenue": "credit",
}

DEFAULT_GROUPS: list[tuple[str, str, str]] = [
    ("100", "Assets", "asset"),
    ("200", "Liabilities", "liability"),
    ("300", "Equity", "equity"),
    ("400", "Revenue", "revenue"),
    ("500", "Expenses", "expense"),
]

# (code, name, account_type, group_code, is_control, is_system)
BASE_COA_ACCOUNTS: list[tuple[str, str, str, str, bool, bool]] = [
    ("1000", "Cash on Hand", "asset", "100", False, True),
    ("1010", "Bank Accounts", "asset", "100", True, True),
    ("1100", "Accounts Receivable", "asset", "100", True, True),
    ("1200", "Inventory", "asset", "100", False, True),
    ("1300", "Input VAT Recoverable", "asset", "100", False, True),
    ("1400", "Prepaid Expenses", "asset", "100", False, False),
    ("1500", "Fixed Assets", "asset", "100", False, True),
    ("1510", "Accumulated Depreciation", "asset", "100", False, True),
    ("2000", "Accounts Payable", "liability", "200", True, True),
    ("2100", "Tax Payable", "liability", "200", False, True),
    ("2110", "VAT Payable", "liability", "200", False, True),
    ("2200", "Loans & Borrowings", "liability", "200", False, False),
    ("2300", "Accrued Expenses", "liability", "200", False, False),
    ("3000", "Owner Capital", "equity", "300", False, True),
    ("3100", "Retained Earnings", "equity", "300", False, True),
    ("3200", "Current Year Earnings", "equity", "300", False, True),
    ("4000", "Sales Revenue", "revenue", "400", False, True),
    ("4010", "Service Revenue", "revenue", "400", False, True),
    ("4020", "Sales Returns & Allowances", "revenue", "400", False, True),
    ("4900", "Other Income", "revenue", "400", False, False),
    ("5000", "Cost of Goods Sold", "expense", "500", False, True),
    ("5010", "Purchase Expenses", "expense", "500", False, True),
    ("5100", "Rent Expense", "expense", "500", False, False),
    ("5200", "Salaries & Wages", "expense", "500", False, False),
    ("5300", "Utilities Expense", "expense", "500", False, False),
    ("5400", "Marketing Expense", "expense", "500", False, False),
    ("5500", "Transportation & Logistics", "expense", "500", False, False),
    ("5600", "Depreciation Expense", "expense", "500", False, True),
    ("5700", "Operating Expenses", "expense", "500", False, True),
    ("5800", "Gain/Loss on Asset Disposal", "expense", "500", False, True),
]

INDUSTRY_EXTRA_ACCOUNTS: dict[str, list[tuple[str, str, str, str, bool, bool]]] = {
    "retail": [
        ("4050", "POS Retail Sales", "revenue", "400", False, False),
        ("5450", "Store Display & Packaging", "expense", "500", False, False),
    ],
    "wholesale": [
        ("4060", "Bulk Distribution Revenue", "revenue", "400", False, False),
        ("5550", "Freight & Warehousing", "expense", "500", False, False),
    ],
    "manufacturing": [
        ("1210", "Raw Materials Inventory", "asset", "100", False, False),
        ("1220", "Work in Progress (WIP)", "asset", "100", False, False),
        ("5020", "Direct Factory Labor", "expense", "500", False, False),
        ("5030", "Manufacturing Overhead", "expense", "500", False, False),
    ],
    "restaurant": [
        ("4070", "Dine-In Food & Beverage", "revenue", "400", False, False),
        ("4075", "Delivery & Takeaway Sales", "revenue", "400", False, False),
        ("5040", "Kitchen & Ingredients Cost", "expense", "500", False, False),
    ],
    "service": [
        ("4080", "Consulting & Retainer Fees", "revenue", "400", False, False),
        ("5250", "Subcontractor Costs", "expense", "500", False, False),
    ],
}

NEPAL_MONTH_LABELS = [
    "Shrawan",
    "Bhadra",
    "Ashwin",
    "Kartik",
    "Mangsir",
    "Poush",
    "Magh",
    "Falgun",
    "Chaitra",
    "Baisakh",
    "Jestha",
    "Ashadh",
]


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def log_accounting_audit(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        AccountingAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
        )
    )


def _emit_outbox(
    session: Session, *, tenant_id: uuid.UUID, event_type: str, payload: dict[str, Any]
) -> None:
    session.add(OutboxEvent(tenant_id=tenant_id, event_type=event_type, payload=payload))


# ---------------------------------------------------------------------------
# Chart of Accounts & Groups
# ---------------------------------------------------------------------------


def ensure_default_coa(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    template: str = "standard",
    actor_user_id: uuid.UUID | None = None,
) -> list[ChartOfAccount]:
    """Idempotently seed standard Chart of Accounts + industry template extras."""
    existing_groups = {
        g.code: g
        for g in session.execute(select(AccountGroup).where(AccountGroup.tenant_id == tenant_id))
        .scalars()
        .all()
    }
    for code, name, acc_type in DEFAULT_GROUPS:
        if code not in existing_groups:
            grp = AccountGroup(tenant_id=tenant_id, code=code, name=name, account_type=acc_type)
            session.add(grp)
            session.flush()
            existing_groups[code] = grp

    existing_accs = {
        a.code: a
        for a in session.execute(
            select(ChartOfAccount).where(ChartOfAccount.tenant_id == tenant_id)
        )
        .scalars()
        .all()
    }

    rows_to_seed = list(BASE_COA_ACCOUNTS) + INDUSTRY_EXTRA_ACCOUNTS.get(template, [])
    created: list[ChartOfAccount] = []
    for code, name, acc_type, grp_code, is_ctrl, is_sys in rows_to_seed:
        if code in existing_accs:
            continue
        # Contra-asset Accumulated Depreciation has credit normal balance
        norm_bal = "credit" if code == "1510" else NORMAL_BALANCE_BY_TYPE[acc_type]
        if code == "4020":
            norm_bal = "debit"
        acc = ChartOfAccount(
            tenant_id=tenant_id,
            code=code,
            name=name,
            account_type=acc_type,
            normal_balance=norm_bal,
            group_id=existing_groups[grp_code].id if grp_code in existing_groups else None,
            is_control_account=is_ctrl,
            is_system=is_sys,
            is_active=True,
        )
        session.add(acc)
        created.append(acc)

    if created:
        session.flush()
        log_accounting_audit(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="coa.seeded",
            resource_type="chart_of_accounts",
            resource_id=template,
            details={"created_count": len(created), "template": template},
        )
    return list(
        session.execute(
            select(ChartOfAccount)
            .where(ChartOfAccount.tenant_id == tenant_id)
            .order_by(ChartOfAccount.code.asc())
        )
        .scalars()
        .all()
    )


def get_account_by_code(session: Session, tenant_id: uuid.UUID, code: str) -> ChartOfAccount:
    acc = session.execute(
        select(ChartOfAccount).where(
            ChartOfAccount.tenant_id == tenant_id, ChartOfAccount.code == code
        )
    ).scalar_one_or_none()
    if acc is None:
        ensure_default_coa(session, tenant_id)
        acc = session.execute(
            select(ChartOfAccount).where(
                ChartOfAccount.tenant_id == tenant_id, ChartOfAccount.code == code
            )
        ).scalar_one_or_none()
    if acc is None:
        raise AppError(
            code="ACCOUNT_NOT_FOUND",
            message=f"Chart of Accounts entry '{code}' not found.",
            status_code=404,
        )
    return acc


def create_account_group(
    session: Session, *, tenant_id: uuid.UUID, payload: AccountGroupCreate
) -> AccountGroup:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(AccountGroup.id).where(
            AccountGroup.tenant_id == tenant_id, AccountGroup.code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(code="GROUP_EXISTS", message="Account group code exists.", status_code=409)
    grp = AccountGroup(
        tenant_id=tenant_id,
        code=code,
        name=payload.name.strip(),
        account_type=payload.account_type,
        parent_id=payload.parent_id,
    )
    session.add(grp)
    session.flush()
    session.refresh(grp)
    session.commit()
    return grp


def list_account_groups(session: Session, tenant_id: uuid.UUID) -> list[AccountGroup]:
    return list(
        session.execute(
            select(AccountGroup)
            .where(AccountGroup.tenant_id == tenant_id)
            .order_by(AccountGroup.code.asc())
        )
        .scalars()
        .all()
    )


def create_account(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: AccountCreate,
) -> ChartOfAccount:
    code = payload.code.strip().upper()
    dup = session.execute(
        select(ChartOfAccount.id).where(
            ChartOfAccount.tenant_id == tenant_id, ChartOfAccount.code == code
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="ACCOUNT_EXISTS", message="Account code already exists.", status_code=409
        )

    if payload.parent_id is not None:
        parent = session.get(ChartOfAccount, payload.parent_id)
        if parent is None or parent.tenant_id != tenant_id:
            raise AppError(
                code="PARENT_NOT_FOUND", message="Parent account not found.", status_code=404
            )

    norm_bal = payload.normal_balance or NORMAL_BALANCE_BY_TYPE[payload.account_type]
    acc = ChartOfAccount(
        tenant_id=tenant_id,
        code=code,
        name=payload.name.strip(),
        account_type=payload.account_type,
        normal_balance=norm_bal,
        group_id=payload.group_id,
        parent_id=payload.parent_id,
        description=payload.description,
        opening_balance=round_money(payload.opening_balance),
        is_control_account=payload.is_control_account,
        is_system=False,
        is_active=True,
    )
    session.add(acc)
    session.flush()
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="account.created",
        resource_type="chart_of_accounts",
        resource_id=str(acc.id),
        details={"code": acc.code, "type": acc.account_type},
    )
    session.refresh(acc)
    session.commit()
    return acc


def update_account(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    account_id: uuid.UUID,
    payload: AccountUpdate,
) -> ChartOfAccount:
    acc = session.get(ChartOfAccount, account_id)
    if acc is None or acc.tenant_id != tenant_id:
        raise AppError(code="ACCOUNT_NOT_FOUND", message="Account not found.", status_code=404)
    if payload.name is not None:
        acc.name = payload.name.strip()
    if payload.group_id is not None:
        acc.group_id = payload.group_id
    if payload.parent_id is not None:
        if payload.parent_id == acc.id:
            raise AppError(
                code="INVALID_PARENT", message="Account cannot be its own parent.", status_code=400
            )
        acc.parent_id = payload.parent_id
    if payload.description is not None:
        acc.description = payload.description
    if payload.opening_balance is not None:
        acc.opening_balance = round_money(payload.opening_balance)
    if payload.is_active is not None:
        acc.is_active = payload.is_active
    session.flush()
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="account.updated",
        resource_type="chart_of_accounts",
        resource_id=str(acc.id),
        details={"code": acc.code, "is_active": acc.is_active},
    )
    session.refresh(acc)
    session.commit()
    return acc


def delete_account(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    account_id: uuid.UUID,
) -> None:
    acc = session.get(ChartOfAccount, account_id)
    if acc is None or acc.tenant_id != tenant_id:
        raise AppError(code="ACCOUNT_NOT_FOUND", message="Account not found.", status_code=404)
    if acc.is_system:
        raise AppError(
            code="SYSTEM_ACCOUNT_PROTECTED",
            message="System accounts cannot be deleted; deactivate instead.",
            status_code=409,
        )
    used = session.execute(
        select(JournalLine.id)
        .where(JournalLine.tenant_id == tenant_id, JournalLine.account_id == account_id)
        .limit(1)
    ).scalar_one_or_none()
    if used is not None:
        raise AppError(
            code="ACCOUNT_IN_USE",
            message=(
                "Accounts referenced by journal transactions cannot be deleted; deactivate instead."
            ),
            status_code=409,
        )
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="account.deleted",
        resource_type="chart_of_accounts",
        resource_id=str(acc.id),
        details={"code": acc.code},
    )
    session.delete(acc)
    session.commit()


def list_accounts(
    session: Session, tenant_id: uuid.UUID, *, account_type: str | None = None
) -> list[ChartOfAccount]:
    stmt = select(ChartOfAccount).where(ChartOfAccount.tenant_id == tenant_id)
    if account_type:
        stmt = stmt.where(ChartOfAccount.account_type == account_type)
    rows = list(session.execute(stmt.order_by(ChartOfAccount.code.asc())).scalars().all())
    if not rows and not account_type:
        ensure_default_coa(session, tenant_id)
        session.commit()
        rows = list(session.execute(stmt.order_by(ChartOfAccount.code.asc())).scalars().all())
    return rows


# ---------------------------------------------------------------------------
# Fiscal Years & Accounting Periods
# ---------------------------------------------------------------------------


def _build_periods(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    fy: FiscalYear,
    calendar_type: str,
) -> list[AccountingPeriod]:
    from calendar import monthrange

    periods: list[AccountingPeriod] = []
    cur = fy.start_date
    idx = 1
    while cur <= fy.end_date and idx <= 12:
        last_day = monthrange(cur.year, cur.month)[1]
        end = date(cur.year, cur.month, last_day)
        if end > fy.end_date or idx == 12:
            end = fy.end_date
        label = (
            NEPAL_MONTH_LABELS[idx - 1]
            if calendar_type == "nepal_bs" and idx <= len(NEPAL_MONTH_LABELS)
            else cur.strftime("%b %Y")
        )
        p = AccountingPeriod(
            tenant_id=tenant_id,
            fiscal_year_id=fy.id,
            period_number=idx,
            name=label,
            start_date=cur,
            end_date=end,
            status="open",
        )
        session.add(p)
        periods.append(p)
        if end >= fy.end_date:
            break
        cur = date(end.year + 1, 1, 1) if end.month == 12 else date(end.year, end.month + 1, 1)
        idx += 1
    session.flush()
    return periods


def create_fiscal_year(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: FiscalYearCreate,
) -> tuple[FiscalYear, list[AccountingPeriod]]:
    if payload.end_date < payload.start_date:
        raise AppError(
            code="INVALID_DATE_RANGE",
            message="Fiscal year end_date must be >= start_date.",
            status_code=400,
        )
    dup = session.execute(
        select(FiscalYear.id).where(
            FiscalYear.tenant_id == tenant_id, FiscalYear.name == payload.name.strip()
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="FISCAL_YEAR_EXISTS", message="Fiscal year name already exists.", status_code=409
        )

    if payload.is_current:
        session.execute(
            select(FiscalYear).where(
                FiscalYear.tenant_id == tenant_id, FiscalYear.is_current.is_(True)
            )
        )
        for existing in session.execute(
            select(FiscalYear).where(
                FiscalYear.tenant_id == tenant_id, FiscalYear.is_current.is_(True)
            )
        ).scalars():
            existing.is_current = False

    fy = FiscalYear(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_current=payload.is_current,
        status="open",
    )
    session.add(fy)
    session.flush()
    periods = (
        _build_periods(session, tenant_id=tenant_id, fy=fy, calendar_type=payload.calendar_type)
        if payload.create_monthly_periods
        else []
    )
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="fiscal_year.created",
        resource_type="fiscal_year",
        resource_id=str(fy.id),
        details={"name": fy.name, "periods": len(periods)},
    )
    session.commit()
    return fy, periods


def list_fiscal_years(
    session: Session, tenant_id: uuid.UUID
) -> list[tuple[FiscalYear, list[AccountingPeriod]]]:
    fys = list(
        session.execute(
            select(FiscalYear)
            .where(FiscalYear.tenant_id == tenant_id)
            .order_by(FiscalYear.start_date.desc())
        )
        .scalars()
        .all()
    )
    result: list[tuple[FiscalYear, list[AccountingPeriod]]] = []
    for fy in fys:
        periods = list(
            session.execute(
                select(AccountingPeriod)
                .where(AccountingPeriod.fiscal_year_id == fy.id)
                .order_by(AccountingPeriod.period_number.asc())
            )
            .scalars()
            .all()
        )
        result.append((fy, periods))
    return result


def resolve_open_period(
    session: Session, *, tenant_id: uuid.UUID, entry_date: date
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """Validate that entry_date is not inside a closed/locked fiscal year or period."""
    period = session.execute(
        select(AccountingPeriod).where(
            AccountingPeriod.tenant_id == tenant_id,
            AccountingPeriod.start_date <= entry_date,
            AccountingPeriod.end_date >= entry_date,
        )
    ).scalar_one_or_none()
    if period is not None:
        if period.status in ("closed", "locked"):
            raise AppError(
                code="PERIOD_CLOSED",
                message=f"Accounting period '{period.name}' is {period.status}; posting rejected.",
                status_code=status.HTTP_409_CONFLICT,
            )
        fy = session.get(FiscalYear, period.fiscal_year_id)
        if fy is not None and fy.status in ("closed", "locked"):
            raise AppError(
                code="FISCAL_YEAR_CLOSED",
                message=f"Fiscal year '{fy.name}' is {fy.status}; posting rejected.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return period.fiscal_year_id, period.id

    fy = session.execute(
        select(FiscalYear).where(
            FiscalYear.tenant_id == tenant_id,
            FiscalYear.start_date <= entry_date,
            FiscalYear.end_date >= entry_date,
        )
    ).scalar_one_or_none()
    if fy is not None:
        if fy.status in ("closed", "locked"):
            raise AppError(
                code="FISCAL_YEAR_CLOSED",
                message=f"Fiscal year '{fy.name}' is {fy.status}; posting rejected.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return fy.id, None
    return None, None


def transition_period_status(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    period_id: uuid.UUID,
    new_status: str,
) -> AccountingPeriod:
    if new_status not in ("open", "closed", "locked"):
        raise AppError(code="INVALID_STATUS", message="Unsupported period status.", status_code=400)
    period = session.get(AccountingPeriod, period_id)
    if period is None or period.tenant_id != tenant_id:
        raise AppError(
            code="PERIOD_NOT_FOUND", message="Accounting period not found.", status_code=404
        )
    old_status = period.status
    period.status = new_status
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action=f"period.{new_status}",
        resource_type="accounting_period",
        resource_id=str(period.id),
        details={"from": old_status, "to": new_status, "name": period.name},
    )
    session.commit()
    return period


# ---------------------------------------------------------------------------
# Journal Engine (Double-Entry, Immutable, Idempotent)
# ---------------------------------------------------------------------------


def _assemble_journal(session: Session, je: JournalEntry) -> JournalEntryOut:
    rows = session.execute(
        select(JournalLine, ChartOfAccount.code, ChartOfAccount.name)
        .join(ChartOfAccount, ChartOfAccount.id == JournalLine.account_id)
        .where(JournalLine.journal_entry_id == je.id)
    ).all()
    lines_out = [
        JournalLineOut(
            id=line.id,
            account_id=line.account_id,
            account_code=code,
            account_name=name,
            debit=line.debit,
            credit=line.credit,
            description=line.description,
            customer_id=line.customer_id,
            supplier_id=line.supplier_id,
            cost_centre=line.cost_centre,
        )
        for line, code, name in rows
    ]
    return JournalEntryOut(
        id=je.id,
        journal_number=je.journal_number,
        entry_date=je.entry_date,
        fiscal_year_id=je.fiscal_year_id,
        period_id=je.period_id,
        reference_number=je.reference_number,
        description=je.description,
        source_module=je.source_module,
        source_id=je.source_id,
        total_debit=je.total_debit,
        total_credit=je.total_credit,
        status=je.status,
        reversal_of_id=je.reversal_of_id,
        reversed_by_id=je.reversed_by_id,
        is_recurring=je.is_recurring,
        recurring_frequency=je.recurring_frequency,
        created_by=je.created_by,
        approved_by=je.approved_by,
        posted_at=je.posted_at,
        created_at=je.created_at,
        lines=lines_out,
    )


def _update_account_balances_for_journal(
    session: Session, je: JournalEntry, lines: list[JournalLine]
) -> None:
    """Increment materialized account_balances atomically inside the posting transaction."""
    for line in lines:
        acc = session.get(ChartOfAccount, line.account_id)
        if acc is None:
            continue
        bal = session.execute(
            select(AccountBalance)
            .where(
                AccountBalance.tenant_id == je.tenant_id,
                AccountBalance.account_id == line.account_id,
                AccountBalance.fiscal_year_id == je.fiscal_year_id,
                AccountBalance.period_id == je.period_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if bal is None:
            bal = AccountBalance(
                tenant_id=je.tenant_id,
                account_id=line.account_id,
                fiscal_year_id=je.fiscal_year_id,
                period_id=je.period_id,
                debit_total=ZERO,
                credit_total=ZERO,
                closing_balance=ZERO,
            )
            session.add(bal)
            session.flush()
        bal.debit_total = round_money(bal.debit_total + line.debit)
        bal.credit_total = round_money(bal.credit_total + line.credit)
        if acc.normal_balance == "debit":
            bal.closing_balance = round_money(bal.debit_total - bal.credit_total)
        else:
            bal.closing_balance = round_money(bal.credit_total - bal.debit_total)


def _validate_journal_lines(
    session: Session, *, tenant_id: uuid.UUID, lines: list[JournalLineIn]
) -> tuple[Decimal, Decimal]:
    if len(lines) < 2:
        raise AppError(
            code="MIN_JOURNAL_LINES",
            message="Each journal entry must contain at least two lines.",
            status_code=400,
        )
    tot_dr = ZERO
    tot_cr = ZERO
    for idx, line in enumerate(lines, start=1):
        dr = round_money(line.debit)
        cr = round_money(line.credit)
        if dr < ZERO or cr < ZERO:
            raise AppError(
                code="NEGATIVE_AMOUNT",
                message=f"Line {idx}: debit and credit must be non-negative.",
                status_code=400,
            )
        if dr > ZERO and cr > ZERO:
            raise AppError(
                code="BOTH_SIDES_NON_ZERO",
                message=f"Line {idx}: cannot contain both debit and credit.",
                status_code=400,
            )
        if dr == ZERO and cr == ZERO:
            raise AppError(
                code="ZERO_JOURNAL_LINE",
                message=f"Line {idx}: either debit or credit must be greater than zero.",
                status_code=400,
            )
        acc = session.get(ChartOfAccount, line.account_id)
        if acc is None or acc.tenant_id != tenant_id:
            raise AppError(
                code="ACCOUNT_NOT_FOUND",
                message=f"Line {idx}: account not found.",
                status_code=404,
            )
        if not acc.is_active:
            raise AppError(
                code="ACCOUNT_INACTIVE",
                message=f"Line {idx}: account '{acc.code}' is inactive.",
                status_code=409,
            )
        tot_dr += dr
        tot_cr += cr
    return round_money(tot_dr), round_money(tot_cr)


def create_journal_internal(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    payload: JournalEntryCreate,
    allow_closed_period_override: bool = False,
    reversal_of_id: uuid.UUID | None = None,
) -> JournalEntry:
    """Create (and optionally post) a journal entry within the caller's transaction."""
    if payload.idempotency_key:
        existing = session.execute(
            select(JournalEntry).where(
                JournalEntry.tenant_id == tenant_id,
                JournalEntry.idempotency_key == payload.idempotency_key,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

    entry_date = payload.entry_date or date.today()
    fy_id: uuid.UUID | None = None
    period_id: uuid.UUID | None = None
    if not allow_closed_period_override:
        fy_id, period_id = resolve_open_period(session, tenant_id=tenant_id, entry_date=entry_date)
    else:
        fy_row = session.execute(
            select(FiscalYear).where(
                FiscalYear.tenant_id == tenant_id,
                FiscalYear.start_date <= entry_date,
                FiscalYear.end_date >= entry_date,
            )
        ).scalar_one_or_none()
        fy_id = fy_row.id if fy_row else None

    tot_dr, tot_cr = _validate_journal_lines(session, tenant_id=tenant_id, lines=payload.lines)
    if payload.post_immediately and (tot_dr != tot_cr or tot_dr <= ZERO):
        raise AppError(
            code="UNBALANCED_JOURNAL",
            message=f"Unbalanced journal entry: debits ({tot_dr}) != credits ({tot_cr}).",
            status_code=400,
        )

    jnum = next_document_number(session, tenant_id=tenant_id, doc_type="journal", prefix="JRN")
    je = JournalEntry(
        tenant_id=tenant_id,
        journal_number=jnum,
        entry_date=entry_date,
        fiscal_year_id=fy_id,
        period_id=period_id,
        reference_number=payload.reference_number,
        description=payload.description.strip(),
        source_module=payload.source_module,
        source_id=payload.source_id,
        idempotency_key=payload.idempotency_key,
        total_debit=tot_dr,
        total_credit=tot_cr,
        status="draft",
        reversal_of_id=reversal_of_id,
        is_recurring=payload.is_recurring,
        recurring_frequency=payload.recurring_frequency,
        created_by=actor_user_id,
    )
    session.add(je)
    session.flush()

    orm_lines: list[JournalLine] = []
    for line in payload.lines:
        jl = JournalLine(
            tenant_id=tenant_id,
            journal_entry_id=je.id,
            account_id=line.account_id,
            debit=round_money(line.debit),
            credit=round_money(line.credit),
            description=line.description,
            customer_id=line.customer_id,
            supplier_id=line.supplier_id,
            cost_centre=line.cost_centre,
        )
        session.add(jl)
        orm_lines.append(jl)
    session.flush()

    if payload.post_immediately:
        je.status = "posted"
        je.approved_by = actor_user_id
        je.posted_at = _utc_now()
        session.flush()
        _update_account_balances_for_journal(session, je, orm_lines)
        log_accounting_audit(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="journal.posted",
            resource_type="journal_entry",
            resource_id=str(je.id),
            details={
                "journal_number": je.journal_number,
                "source_module": je.source_module,
                "total": str(tot_dr),
            },
        )
        _emit_outbox(
            session,
            tenant_id=tenant_id,
            event_type="accounting.journal.posted",
            payload={"journal_id": str(je.id), "journal_number": je.journal_number},
        )
    else:
        log_accounting_audit(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="journal.created_draft",
            resource_type="journal_entry",
            resource_id=str(je.id),
            details={"journal_number": je.journal_number},
        )
    return je


def create_journal_entry(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: JournalEntryCreate,
) -> JournalEntryOut:
    je = create_journal_internal(
        session, tenant_id=tenant_id, actor_user_id=actor_user_id, payload=payload
    )
    out = _assemble_journal(session, je)
    session.commit()
    return out


def post_journal_entry(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    journal_id: uuid.UUID,
) -> JournalEntryOut:
    je = session.execute(
        select(JournalEntry)
        .where(JournalEntry.id == journal_id, JournalEntry.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if je is None:
        raise AppError(
            code="JOURNAL_NOT_FOUND", message="Journal entry not found.", status_code=404
        )
    if je.status != "draft":
        raise AppError(
            code="JOURNAL_ALREADY_POSTED",
            message=f"Journal entry is already '{je.status}'.",
            status_code=409,
        )
    fy_id, period_id = resolve_open_period(session, tenant_id=tenant_id, entry_date=je.entry_date)
    lines = list(
        session.execute(select(JournalLine).where(JournalLine.journal_entry_id == je.id))
        .scalars()
        .all()
    )
    if len(lines) < 2:
        raise AppError(
            code="MIN_JOURNAL_LINES", message="Journal needs at least 2 lines.", status_code=400
        )
    tot_dr = round_money(sum((ln.debit for ln in lines), ZERO))
    tot_cr = round_money(sum((ln.credit for ln in lines), ZERO))
    if tot_dr != tot_cr or tot_dr <= ZERO:
        raise AppError(
            code="UNBALANCED_JOURNAL",
            message=f"Unbalanced journal: debits ({tot_dr}) != credits ({tot_cr}).",
            status_code=400,
        )
    je.fiscal_year_id = fy_id
    je.period_id = period_id
    je.total_debit = tot_dr
    je.total_credit = tot_cr
    je.status = "posted"
    je.approved_by = actor_user_id
    je.posted_at = _utc_now()
    session.flush()
    _update_account_balances_for_journal(session, je, lines)
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="journal.posted",
        resource_type="journal_entry",
        resource_id=str(je.id),
        details={"journal_number": je.journal_number, "total": str(tot_dr)},
    )
    _emit_outbox(
        session,
        tenant_id=tenant_id,
        event_type="accounting.journal.posted",
        payload={"journal_id": str(je.id), "journal_number": je.journal_number},
    )
    out = _assemble_journal(session, je)
    session.commit()
    return out


def reverse_journal_entry(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    journal_id: uuid.UUID,
    entry_date: date | None = None,
    reason: str | None = None,
) -> JournalEntryOut:
    orig = session.execute(
        select(JournalEntry)
        .where(JournalEntry.id == journal_id, JournalEntry.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if orig is None:
        raise AppError(
            code="JOURNAL_NOT_FOUND", message="Journal entry not found.", status_code=404
        )
    if orig.status != "posted":
        raise AppError(
            code="CANNOT_REVERSE",
            message=f"Only posted journals can be reversed (status: '{orig.status}').",
            status_code=409,
        )

    orig_lines = list(
        session.execute(select(JournalLine).where(JournalLine.journal_entry_id == orig.id))
        .scalars()
        .all()
    )
    rev_lines = [
        JournalLineIn(
            account_id=ln.account_id,
            debit=ln.credit,
            credit=ln.debit,
            description=f"Reversal: {ln.description or ''}".strip(),
            customer_id=ln.customer_id,
            supplier_id=ln.supplier_id,
            cost_centre=ln.cost_centre,
        )
        for ln in orig_lines
    ]
    desc = f"Reversal of {orig.journal_number}" + (f" — {reason}" if reason else "")
    rev_je = create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=entry_date or date.today(),
            reference_number=orig.journal_number,
            description=desc[:400],
            source_module="reversal",
            source_id=str(orig.id),
            idempotency_key=f"reversal:{orig.id}",
            post_immediately=True,
            lines=rev_lines,
        ),
        reversal_of_id=orig.id,
    )
    orig.status = "reversed"
    orig.reversed_by_id = rev_je.id
    session.flush()
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="journal.reversed",
        resource_type="journal_entry",
        resource_id=str(orig.id),
        details={"reversed_by": rev_je.journal_number, "reason": reason},
    )
    out = _assemble_journal(session, rev_je)
    session.commit()
    return out


def list_journals(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    status_filter: str | None = None,
    source_module: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[JournalEntryOut], int]:
    stmt = select(JournalEntry).where(JournalEntry.tenant_id == tenant_id)
    if status_filter:
        stmt = stmt.where(JournalEntry.status == status_filter)
    if source_module:
        stmt = stmt.where(JournalEntry.source_module == source_module)
    total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = (
        session.execute(
            stmt.order_by(JournalEntry.entry_date.desc(), JournalEntry.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )
    return [_assemble_journal(session, je) for je in rows], total


def get_journal(session: Session, tenant_id: uuid.UUID, journal_id: uuid.UUID) -> JournalEntryOut:
    je = session.get(JournalEntry, journal_id)
    if je is None or je.tenant_id != tenant_id:
        raise AppError(
            code="JOURNAL_NOT_FOUND", message="Journal entry not found.", status_code=404
        )
    return _assemble_journal(session, je)


# ---------------------------------------------------------------------------
# Year-End Closing
# ---------------------------------------------------------------------------


def close_fiscal_year(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    fiscal_year_id: uuid.UUID,
    notes: str | None = None,
    retained_earnings_code: str = "3100",
) -> FinancialClosingRecord:
    fy = session.execute(
        select(FiscalYear)
        .where(FiscalYear.id == fiscal_year_id, FiscalYear.tenant_id == tenant_id)
        .with_for_update()
    ).scalar_one_or_none()
    if fy is None:
        raise AppError(
            code="FISCAL_YEAR_NOT_FOUND", message="Fiscal year not found.", status_code=404
        )
    if fy.status in ("closed", "locked"):
        raise AppError(
            code="FISCAL_YEAR_ALREADY_CLOSED",
            message=f"Fiscal year '{fy.name}' is already {fy.status}.",
            status_code=409,
        )

    # Calculate net income from posted/reversed revenue & expense lines in this FY date range
    rows = session.execute(
        select(
            ChartOfAccount.id,
            ChartOfAccount.account_type,
            func.coalesce(func.sum(JournalLine.debit), 0),
            func.coalesce(func.sum(JournalLine.credit), 0),
        )
        .join(JournalLine, JournalLine.account_id == ChartOfAccount.id)
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(
            JournalEntry.tenant_id == tenant_id,
            JournalEntry.status.in_(("posted", "reversed")),
            JournalEntry.entry_date >= fy.start_date,
            JournalEntry.entry_date <= fy.end_date,
            ChartOfAccount.account_type.in_(("revenue", "expense")),
        )
        .group_by(ChartOfAccount.id, ChartOfAccount.account_type)
    ).all()

    closing_lines: list[JournalLineIn] = []
    net_income = ZERO
    for acc_id, acc_type, dr_raw, cr_raw in rows:
        dr = round_money(Decimal(str(dr_raw)))
        cr = round_money(Decimal(str(cr_raw)))
        if acc_type == "revenue":
            net = round_money(cr - dr)
            if net > ZERO:
                closing_lines.append(
                    JournalLineIn(account_id=acc_id, debit=net, description="FY Close")
                )
                net_income += net
            elif net < ZERO:
                closing_lines.append(
                    JournalLineIn(account_id=acc_id, credit=abs(net), description="FY Close")
                )
                net_income += net
        else:
            net = round_money(dr - cr)
            if net > ZERO:
                closing_lines.append(
                    JournalLineIn(account_id=acc_id, credit=net, description="FY Close")
                )
                net_income -= net
            elif net < ZERO:
                closing_lines.append(
                    JournalLineIn(account_id=acc_id, debit=abs(net), description="FY Close")
                )
                net_income -= net

    net_income = round_money(net_income)
    closing_je_id: uuid.UUID | None = None
    if closing_lines and net_income != ZERO:
        re_acc = get_account_by_code(session, tenant_id, retained_earnings_code)
        if net_income > ZERO:
            closing_lines.append(
                JournalLineIn(
                    account_id=re_acc.id,
                    credit=net_income,
                    description=f"Net income transfer for {fy.name}",
                )
            )
        else:
            closing_lines.append(
                JournalLineIn(
                    account_id=re_acc.id,
                    debit=abs(net_income),
                    description=f"Net loss transfer for {fy.name}",
                )
            )
        closing_je = create_journal_internal(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            payload=JournalEntryCreate(
                entry_date=fy.end_date,
                reference_number=f"CLOSE-{fy.name}",
                description=f"Year-end closing entry for {fy.name}",
                source_module="year_end_closing",
                source_id=str(fy.id),
                idempotency_key=f"fy-close:{fy.id}",
                post_immediately=True,
                lines=closing_lines,
            ),
            allow_closed_period_override=True,
        )
        closing_je_id = closing_je.id

    fy.status = "closed"
    fy.closed_at = _utc_now()
    fy.is_current = False
    for period in session.execute(
        select(AccountingPeriod).where(AccountingPeriod.fiscal_year_id == fy.id)
    ).scalars():
        period.status = "closed"

    rec = FinancialClosingRecord(
        tenant_id=tenant_id,
        fiscal_year_id=fy.id,
        closing_journal_id=closing_je_id,
        net_income=net_income,
        notes=notes,
        closed_by=actor_user_id,
    )
    session.add(rec)
    session.flush()
    log_accounting_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="fiscal_year.closed",
        resource_type="fiscal_year",
        resource_id=str(fy.id),
        details={"net_income": str(net_income), "closing_journal_id": str(closing_je_id)},
    )
    session.refresh(rec)
    session.commit()
    return rec


# ---------------------------------------------------------------------------
# Automated Operational Posting Hooks (Phase 5 -> Phase 6, Strictly Idempotent)
# ---------------------------------------------------------------------------


def post_sale_journal(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    sales_doc_id: uuid.UUID,
    document_number: str,
    entry_date: date,
    customer_id: uuid.UUID,
    subtotal_net: Decimal,
    tax_total: Decimal,
    grand_total: Decimal,
    paid_amount: Decimal,
    cogs_total: Decimal = ZERO,
    payment_method: str = "cash",
) -> JournalEntry | None:
    """Debit Cash/Bank + AR; Credit Sales Revenue + VAT Payable; post COGS/Inventory if > 0."""
    net = round_money(subtotal_net)
    tax = round_money(tax_total)
    total = round_money(grand_total)
    paid = round_money(min(paid_amount, total))
    ar_amt = round_money(total - paid)
    if total <= ZERO:
        return None

    cash_code = (
        "1010"
        if payment_method in ("bank_transfer", "card", "cheque", "digital_wallet")
        else "1000"
    )
    lines: list[JournalLineIn] = []
    if paid > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, cash_code).id,
                debit=paid,
                description=f"Payment received on {document_number}",
                customer_id=customer_id,
            )
        )
    if ar_amt > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "1100").id,
                debit=ar_amt,
                description=f"Receivable on {document_number}",
                customer_id=customer_id,
            )
        )
    if net > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "4000").id,
                credit=net,
                description=f"Sales revenue {document_number}",
                customer_id=customer_id,
            )
        )
    if tax > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "2110").id,
                credit=tax,
                description=f"Output VAT on {document_number}",
                customer_id=customer_id,
            )
        )
    cogs = round_money(cogs_total)
    if cogs > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "5000").id,
                debit=cogs,
                description=f"COGS for {document_number}",
            )
        )
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "1200").id,
                credit=cogs,
                description=f"Inventory dispatch for {document_number}",
            )
        )
    if len(lines) < 2:
        return None
    return create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=entry_date,
            reference_number=document_number,
            description=f"Automated sale posting: {document_number}",
            source_module="sales",
            source_id=str(sales_doc_id),
            idempotency_key=f"sale:{sales_doc_id}",
            post_immediately=True,
            lines=lines,
        ),
    )


def post_sale_return_journal(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    return_id: uuid.UUID,
    return_number: str,
    entry_date: date,
    customer_id: uuid.UUID,
    refund_total: Decimal,
    tax_total: Decimal,
    cogs_restored: Decimal = ZERO,
) -> JournalEntry | None:
    total = round_money(refund_total)
    tax = round_money(tax_total)
    net = round_money(total - tax)
    if total <= ZERO:
        return None
    lines: list[JournalLineIn] = []
    if net > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "4020").id,
                debit=net,
                description=f"Sales return {return_number}",
                customer_id=customer_id,
            )
        )
    if tax > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "2110").id,
                debit=tax,
                description=f"VAT reversal on {return_number}",
                customer_id=customer_id,
            )
        )
    lines.append(
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "1100").id,
            credit=total,
            description=f"AR credit for {return_number}",
            customer_id=customer_id,
        )
    )
    cogs = round_money(cogs_restored)
    if cogs > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "1200").id,
                debit=cogs,
                description=f"Inventory restored {return_number}",
            )
        )
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "5000").id,
                credit=cogs,
                description=f"COGS reversal {return_number}",
            )
        )
    return create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=entry_date,
            reference_number=return_number,
            description=f"Sales return posting: {return_number}",
            source_module="sales_return",
            source_id=str(return_id),
            idempotency_key=f"sale-return:{return_id}",
            post_immediately=True,
            lines=lines,
        ),
    )


def post_purchase_receipt_journal(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    grn_id: uuid.UUID,
    grn_number: str,
    entry_date: date,
    supplier_id: uuid.UUID,
    inventory_value: Decimal,
    recoverable_tax: Decimal = ZERO,
) -> JournalEntry | None:
    inv_val = round_money(inventory_value)
    tax = round_money(recoverable_tax)
    total = round_money(inv_val + tax)
    if total <= ZERO:
        return None
    lines: list[JournalLineIn] = [
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "1200").id,
            debit=inv_val,
            description=f"Inventory receipt {grn_number}",
            supplier_id=supplier_id,
        )
    ]
    if tax > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "1300").id,
                debit=tax,
                description=f"Input VAT on {grn_number}",
                supplier_id=supplier_id,
            )
        )
    lines.append(
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "2000").id,
            credit=total,
            description=f"Payable on {grn_number}",
            supplier_id=supplier_id,
        )
    )
    return create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=entry_date,
            reference_number=grn_number,
            description=f"Purchase GRN posting: {grn_number}",
            source_module="purchases",
            source_id=str(grn_id),
            idempotency_key=f"grn:{grn_id}",
            post_immediately=True,
            lines=lines,
        ),
    )


def post_purchase_return_journal(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    return_id: uuid.UUID,
    return_number: str,
    entry_date: date,
    supplier_id: uuid.UUID,
    total_amount: Decimal,
) -> JournalEntry | None:
    amt = round_money(total_amount)
    if amt <= ZERO:
        return None
    lines = [
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "2000").id,
            debit=amt,
            description=f"AP debit on return {return_number}",
            supplier_id=supplier_id,
        ),
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "1200").id,
            credit=amt,
            description=f"Inventory returned {return_number}",
            supplier_id=supplier_id,
        ),
    ]
    return create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=entry_date,
            reference_number=return_number,
            description=f"Purchase return posting: {return_number}",
            source_module="purchase_return",
            source_id=str(return_id),
            idempotency_key=f"purchase-return:{return_id}",
            post_immediately=True,
            lines=lines,
        ),
    )


def post_expense_journal(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    expense_id: uuid.UUID,
    expense_number: str,
    entry_date: date,
    amount: Decimal,
    tax_amount: Decimal,
    payment_method: str = "cash",
    description: str = "",
) -> JournalEntry | None:
    amt = round_money(amount)
    tax = round_money(tax_amount)
    total = round_money(amt + tax)
    if total <= ZERO:
        return None
    cr_code = (
        "1010"
        if payment_method in ("bank_transfer", "card", "cheque", "digital_wallet")
        else ("2000" if payment_method in ("credit", "payable") else "1000")
    )
    lines: list[JournalLineIn] = [
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, "5700").id,
            debit=amt,
            description=description[:250] or f"Expense {expense_number}",
        )
    ]
    if tax > ZERO:
        lines.append(
            JournalLineIn(
                account_id=get_account_by_code(session, tenant_id, "1300").id,
                debit=tax,
                description=f"Recoverable tax on {expense_number}",
            )
        )
    lines.append(
        JournalLineIn(
            account_id=get_account_by_code(session, tenant_id, cr_code).id,
            credit=total,
            description=f"Settlement of {expense_number}",
        )
    )
    return create_journal_internal(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        payload=JournalEntryCreate(
            entry_date=entry_date,
            reference_number=expense_number,
            description=f"Approved expense posting: {expense_number}",
            source_module="expenses",
            source_id=str(expense_id),
            idempotency_key=f"expense:{expense_id}",
            post_immediately=True,
            lines=lines,
        ),
    )
