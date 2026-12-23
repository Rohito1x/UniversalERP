"""Versioned Phase 6 accounting, AR/AP, banking, fiscal-year & fixed asset routes."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.accounting.ar_ap_service import (
    create_supplier_bill,
    get_payables_aging,
    get_receivables_aging,
    list_customer_payments,
    list_payables,
    list_receivables,
    list_supplier_payments,
    record_customer_payment,
    record_supplier_payment,
    reverse_customer_payment,
)
from app.accounting.assets_service import (
    create_asset_category,
    dispose_fixed_asset,
    list_asset_categories,
    list_fixed_assets,
    post_depreciation,
    register_fixed_asset,
)
from app.accounting.banking_service import (
    create_bank_account,
    create_bank_reconciliation,
    create_cash_account,
    list_bank_accounts,
    list_bank_reconciliations,
    list_bank_transactions,
    list_cash_accounts,
    match_reconciliation_transaction,
    record_bank_transaction,
    transfer_between_banks,
)
from app.accounting.schemas import (
    AccountCreate,
    AccountGroupCreate,
    AccountGroupOut,
    AccountingPeriodOut,
    AccountOut,
    AccountUpdate,
    AssetCategoryCreate,
    AssetCategoryOut,
    AssetDisposeRequest,
    BankAccountCreate,
    BankAccountOut,
    BankReconciliationCreate,
    BankReconciliationMatchRequest,
    BankReconciliationOut,
    BankTransactionCreate,
    BankTransactionOut,
    BankTransferCreate,
    CashAccountCreate,
    CashAccountOut,
    CloseFiscalYearRequest,
    CustomerPaymentCreate,
    CustomerPaymentOut,
    DepreciationPostRequest,
    FiscalYearCreate,
    FiscalYearOut,
    FixedAssetCreate,
    FixedAssetOut,
    JournalEntryCreate,
    JournalEntryOut,
    ReverseJournalRequest,
    SeedCoaTemplateRequest,
    SupplierBillCreate,
    SupplierBillOut,
    SupplierPaymentCreate,
    SupplierPaymentOut,
)
from app.accounting.service import (
    close_fiscal_year,
    create_account,
    create_account_group,
    create_fiscal_year,
    create_journal_entry,
    delete_account,
    ensure_default_coa,
    get_journal,
    list_account_groups,
    list_accounts,
    list_fiscal_years,
    list_journals,
    post_journal_entry,
    reverse_journal_entry,
    transition_period_status,
    update_account,
)
from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.database.session import get_db
from app.inventory.schemas import PaginatedResponse
from app.reports.service import get_general_ledger, get_trial_balance

router = APIRouter(prefix="/accounting", tags=["Accounting"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="accounting",
        permission=perm,
    )
    return tid


# ---------------------------------------------------------------------------
# Chart of Accounts & Account Groups
# ---------------------------------------------------------------------------


@router.get("/account-groups", response_model=list[AccountGroupOut])
def get_account_groups(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AccountGroupOut]:
    tid = _auth(db, auth, "accounting:read")
    return [AccountGroupOut.model_validate(g) for g in list_account_groups(db, tid)]


@router.post("/account-groups", response_model=AccountGroupOut, status_code=status.HTTP_201_CREATED)
def post_account_group(
    payload: AccountGroupCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> AccountGroupOut:
    tid = _auth(db, auth, "accounting:write")
    return AccountGroupOut.model_validate(create_account_group(db, tenant_id=tid, payload=payload))


@router.get("/accounts", response_model=list[AccountOut])
def get_accounts(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    account_type: str | None = Query(default=None),
) -> list[AccountOut]:
    tid = _auth(db, auth, "accounting:read")
    return [AccountOut.model_validate(a) for a in list_accounts(db, tid, account_type=account_type)]


@router.post("/accounts", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
def post_account(
    payload: AccountCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> AccountOut:
    tid = _auth(db, auth, "accounting:write")
    return AccountOut.model_validate(
        create_account(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@router.post("/accounts/seed-template", response_model=list[AccountOut])
def post_seed_coa_template(
    payload: SeedCoaTemplateRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AccountOut]:
    tid = _auth(db, auth, "accounting:write")
    rows = ensure_default_coa(db, tid, template=payload.template, actor_user_id=auth.user.id)
    db.commit()
    return [AccountOut.model_validate(a) for a in rows]


@router.put("/accounts/{account_id}", response_model=AccountOut)
def put_account(
    account_id: uuid.UUID,
    payload: AccountUpdate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> AccountOut:
    tid = _auth(db, auth, "accounting:write")
    return AccountOut.model_validate(
        update_account(
            db, tenant_id=tid, actor_user_id=auth.user.id, account_id=account_id, payload=payload
        )
    )


@router.delete("/accounts/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_account(
    account_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    tid = _auth(db, auth, "accounting:write")
    delete_account(db, tenant_id=tid, actor_user_id=auth.user.id, account_id=account_id)


# ---------------------------------------------------------------------------
# Fiscal Years & Periods
# ---------------------------------------------------------------------------


@router.get("/fiscal-years", response_model=list[FiscalYearOut])
def get_fiscal_years(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[FiscalYearOut]:
    tid = _auth(db, auth, "accounting:read")
    out: list[FiscalYearOut] = []
    for fy, periods in list_fiscal_years(db, tid):
        item = FiscalYearOut.model_validate(fy)
        item.periods = [AccountingPeriodOut.model_validate(p) for p in periods]
        out.append(item)
    return out


@router.post("/fiscal-years", response_model=FiscalYearOut, status_code=status.HTTP_201_CREATED)
def post_fiscal_year(
    payload: FiscalYearCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> FiscalYearOut:
    tid = _auth(db, auth, "accounting:close")
    fy, periods = create_fiscal_year(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    item = FiscalYearOut.model_validate(fy)
    item.periods = [AccountingPeriodOut.model_validate(p) for p in periods]
    return item


@router.post("/fiscal-years/{fiscal_year_id}/close")
def post_close_fiscal_year(
    fiscal_year_id: uuid.UUID,
    payload: CloseFiscalYearRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, "accounting:close")
    rec = close_fiscal_year(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        fiscal_year_id=fiscal_year_id,
        notes=payload.notes,
        retained_earnings_code=payload.retained_earnings_account_code,
    )
    return {
        "id": str(rec.id),
        "fiscal_year_id": str(rec.fiscal_year_id),
        "closing_journal_id": str(rec.closing_journal_id) if rec.closing_journal_id else None,
        "net_income": str(rec.net_income),
        "closed_at": rec.closed_at.isoformat(),
    }


@router.post("/periods/{period_id}/{new_status}", response_model=AccountingPeriodOut)
def post_period_status(
    period_id: uuid.UUID,
    new_status: str,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> AccountingPeriodOut:
    tid = _auth(db, auth, "accounting:close")
    return AccountingPeriodOut.model_validate(
        transition_period_status(
            db,
            tenant_id=tid,
            actor_user_id=auth.user.id,
            period_id=period_id,
            new_status=new_status,
        )
    )


# ---------------------------------------------------------------------------
# Journals, General Ledger & Trial Balance
# ---------------------------------------------------------------------------


@router.get("/journals", response_model=PaginatedResponse)
def get_all_journals(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    source_module: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> PaginatedResponse:
    tid = _auth(db, auth, "accounting:read")
    items, total = list_journals(
        db,
        tenant_id=tid,
        status_filter=status_filter,
        source_module=source_module,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("/journals", response_model=JournalEntryOut, status_code=status.HTTP_201_CREATED)
def post_journal(
    payload: JournalEntryCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> JournalEntryOut:
    perm = "accounting:post" if payload.post_immediately else "accounting:write"
    tid = _auth(db, auth, perm)
    return create_journal_entry(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)


@router.get("/journals/{journal_id}", response_model=JournalEntryOut)
def get_single_journal(
    journal_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> JournalEntryOut:
    tid = _auth(db, auth, "accounting:read")
    return get_journal(db, tid, journal_id)


@router.post("/journals/{journal_id}/post", response_model=JournalEntryOut)
def post_draft_journal(
    journal_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> JournalEntryOut:
    tid = _auth(db, auth, "accounting:post")
    return post_journal_entry(db, tenant_id=tid, actor_user_id=auth.user.id, journal_id=journal_id)


@router.post("/journals/{journal_id}/reverse", response_model=JournalEntryOut)
def post_reverse_journal(
    journal_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    payload: ReverseJournalRequest | None = None,
) -> JournalEntryOut:
    tid = _auth(db, auth, "accounting:reverse")
    body = payload or ReverseJournalRequest()
    return reverse_journal_entry(
        db,
        tenant_id=tid,
        actor_user_id=auth.user.id,
        journal_id=journal_id,
        entry_date=body.entry_date,
        reason=body.reason,
    )


@router.get("/ledger")
def get_ledger(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    account_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    cost_centre: str | None = Query(default=None),
) -> dict[str, Any]:
    tid = _auth(db, auth, "accounting:read")
    return get_general_ledger(
        db,
        tenant_id=tid,
        account_id=account_id,
        date_from=date_from,
        date_to=date_to,
        cost_centre=cost_centre,
    )


@router.get("/trial-balance")
def get_tb(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
) -> dict[str, Any]:
    tid = _auth(db, auth, "accounting:read")
    return get_trial_balance(db, tenant_id=tid, date_from=date_from, date_to=date_to)


# ---------------------------------------------------------------------------
# Receivables & Payables
# ---------------------------------------------------------------------------


@router.get("/receivables")
def get_ar(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid = _auth(db, auth, "accounting:read")
    return list_receivables(db, tid)


@router.get("/receivables/aging")
def get_ar_aging(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    as_of: date | None = Query(default=None),
) -> dict[str, Any]:
    tid = _auth(db, auth, "accounting:read")
    return get_receivables_aging(db, tid, as_of=as_of)


@router.get("/customer-payments", response_model=list[CustomerPaymentOut])
def get_cust_payments(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[CustomerPaymentOut]:
    tid = _auth(db, auth, "accounting:read")
    return [CustomerPaymentOut.model_validate(p) for p in list_customer_payments(db, tid)]


@router.post(
    "/customer-payments", response_model=CustomerPaymentOut, status_code=status.HTTP_201_CREATED
)
def post_cust_payment(
    payload: CustomerPaymentCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerPaymentOut:
    tid = _auth(db, auth, "accounting:write")
    return CustomerPaymentOut.model_validate(
        record_customer_payment(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@router.post("/customer-payments/{payment_id}/reverse", response_model=CustomerPaymentOut)
def post_reverse_cust_payment(
    payment_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> CustomerPaymentOut:
    tid = _auth(db, auth, "accounting:reverse")
    return CustomerPaymentOut.model_validate(
        reverse_customer_payment(
            db, tenant_id=tid, actor_user_id=auth.user.id, payment_id=payment_id
        )
    )


@router.get("/payables")
def get_ap(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid = _auth(db, auth, "accounting:read")
    return list_payables(db, tid)


@router.get("/payables/aging")
def get_ap_aging(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    as_of: date | None = Query(default=None),
) -> dict[str, Any]:
    tid = _auth(db, auth, "accounting:read")
    return get_payables_aging(db, tid, as_of=as_of)


@router.post("/supplier-bills", response_model=SupplierBillOut, status_code=status.HTTP_201_CREATED)
def post_supplier_bill(
    payload: SupplierBillCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SupplierBillOut:
    tid = _auth(db, auth, "accounting:write")
    return SupplierBillOut.model_validate(
        create_supplier_bill(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@router.get("/supplier-payments", response_model=list[SupplierPaymentOut])
def get_supp_payments(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[SupplierPaymentOut]:
    tid = _auth(db, auth, "accounting:read")
    return [SupplierPaymentOut.model_validate(p) for p in list_supplier_payments(db, tid)]


@router.post(
    "/supplier-payments", response_model=SupplierPaymentOut, status_code=status.HTTP_201_CREATED
)
def post_supp_payment(
    payload: SupplierPaymentCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> SupplierPaymentOut:
    tid = _auth(db, auth, "accounting:write")
    return SupplierPaymentOut.model_validate(
        record_supplier_payment(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


# ---------------------------------------------------------------------------
# Banking, Cash & Reconciliation
# ---------------------------------------------------------------------------


@router.get("/bank-accounts", response_model=list[BankAccountOut])
def get_banks(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[BankAccountOut]:
    tid = _auth(db, auth, "banking:read")
    return [BankAccountOut.model_validate(b) for b in list_bank_accounts(db, tid)]


@router.post("/bank-accounts", response_model=BankAccountOut, status_code=status.HTTP_201_CREATED)
def post_bank(
    payload: BankAccountCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BankAccountOut:
    tid = _auth(db, auth, "banking:write")
    return BankAccountOut.model_validate(
        create_bank_account(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@router.get("/cash-accounts", response_model=list[CashAccountOut])
def get_cash(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[CashAccountOut]:
    tid = _auth(db, auth, "banking:read")
    return [CashAccountOut.model_validate(c) for c in list_cash_accounts(db, tid)]


@router.post("/cash-accounts", response_model=CashAccountOut, status_code=status.HTTP_201_CREATED)
def post_cash(
    payload: CashAccountCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> CashAccountOut:
    tid = _auth(db, auth, "banking:write")
    return CashAccountOut.model_validate(create_cash_account(db, tenant_id=tid, payload=payload))


@router.get("/bank-transactions", response_model=list[BankTransactionOut])
def get_bank_txs(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    bank_account_id: uuid.UUID | None = Query(default=None),
) -> list[BankTransactionOut]:
    tid = _auth(db, auth, "banking:read")
    return [
        BankTransactionOut.model_validate(t)
        for t in list_bank_transactions(db, tenant_id=tid, bank_account_id=bank_account_id)
    ]


@router.post(
    "/bank-accounts/{bank_account_id}/transactions",
    response_model=BankTransactionOut,
    status_code=status.HTTP_201_CREATED,
)
def post_bank_tx(
    bank_account_id: uuid.UUID,
    payload: BankTransactionCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BankTransactionOut:
    tid = _auth(db, auth, "banking:write")
    return BankTransactionOut.model_validate(
        record_bank_transaction(
            db,
            tenant_id=tid,
            actor_user_id=auth.user.id,
            bank_account_id=bank_account_id,
            payload=payload,
        )
    )


@router.post("/bank-transfers")
def post_bank_transfer(
    payload: BankTransferCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, "banking:write")
    tx_out, tx_in = transfer_between_banks(
        db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload
    )
    return {
        "out": BankTransactionOut.model_validate(tx_out),
        "in": BankTransactionOut.model_validate(tx_in),
    }


@router.get("/bank-reconciliation", response_model=list[BankReconciliationOut])
def get_bank_recs(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[BankReconciliationOut]:
    tid = _auth(db, auth, "banking:read")
    return [BankReconciliationOut.model_validate(r) for r in list_bank_reconciliations(db, tid)]


@router.post(
    "/bank-reconciliation",
    response_model=BankReconciliationOut,
    status_code=status.HTTP_201_CREATED,
)
def post_bank_rec(
    payload: BankReconciliationCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BankReconciliationOut:
    tid = _auth(db, auth, "banking:write")
    return BankReconciliationOut.model_validate(
        create_bank_reconciliation(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@router.post("/bank-reconciliation/{reconciliation_id}/match", response_model=BankTransactionOut)
def post_bank_rec_match(
    reconciliation_id: uuid.UUID,
    payload: BankReconciliationMatchRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BankTransactionOut:
    tid = _auth(db, auth, "banking:write")
    return BankTransactionOut.model_validate(
        match_reconciliation_transaction(
            db,
            tenant_id=tid,
            actor_user_id=auth.user.id,
            reconciliation_id=reconciliation_id,
            payload=payload,
        )
    )


# ---------------------------------------------------------------------------
# Fixed Assets Foundation
# ---------------------------------------------------------------------------


@router.get("/asset-categories", response_model=list[AssetCategoryOut])
def get_asset_cats(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AssetCategoryOut]:
    tid = _auth(db, auth, "accounting:read")
    return [AssetCategoryOut.model_validate(c) for c in list_asset_categories(db, tid)]


@router.post(
    "/asset-categories", response_model=AssetCategoryOut, status_code=status.HTTP_201_CREATED
)
def post_asset_cat(
    payload: AssetCategoryCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> AssetCategoryOut:
    tid = _auth(db, auth, "accounting:write")
    return AssetCategoryOut.model_validate(
        create_asset_category(db, tenant_id=tid, payload=payload)
    )


@router.get("/fixed-assets", response_model=list[FixedAssetOut])
def get_assets(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[FixedAssetOut]:
    tid = _auth(db, auth, "accounting:read")
    return [FixedAssetOut.model_validate(a) for a in list_fixed_assets(db, tid)]


@router.post("/fixed-assets", response_model=FixedAssetOut, status_code=status.HTTP_201_CREATED)
def post_asset(
    payload: FixedAssetCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> FixedAssetOut:
    tid = _auth(db, auth, "accounting:write")
    return FixedAssetOut.model_validate(
        register_fixed_asset(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    )


@router.post("/fixed-assets/{asset_id}/depreciate")
def post_asset_depreciation(
    asset_id: uuid.UUID,
    payload: DepreciationPostRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, "accounting:post")
    dep = post_depreciation(
        db, tenant_id=tid, actor_user_id=auth.user.id, asset_id=asset_id, payload=payload
    )
    return {
        "id": str(dep.id),
        "asset_id": str(dep.asset_id),
        "period_date": dep.period_date.isoformat(),
        "amount": str(dep.amount),
        "accumulated_after": str(dep.accumulated_after),
        "book_value_after": str(dep.book_value_after),
        "journal_entry_id": str(dep.journal_entry_id) if dep.journal_entry_id else None,
    }


@router.post("/fixed-assets/{asset_id}/dispose", response_model=FixedAssetOut)
def post_asset_dispose(
    asset_id: uuid.UUID,
    payload: AssetDisposeRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> FixedAssetOut:
    tid = _auth(db, auth, "accounting:post")
    return FixedAssetOut.model_validate(
        dispose_fixed_asset(
            db, tenant_id=tid, actor_user_id=auth.user.id, asset_id=asset_id, payload=payload
        )
    )
