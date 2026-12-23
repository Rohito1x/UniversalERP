"""Financial reporting & export routes (CSV / XLSX / PDF) under /api/v1/reports."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.core.erp_deps import authorize_module_and_permission
from app.database.session import get_db
from app.reports.service import (
    export_rows_csv,
    export_rows_pdf,
    export_rows_xlsx,
    get_balance_sheet,
    get_cash_flow,
    get_general_ledger,
    get_inventory_valuation_report,
    get_profit_and_loss,
    get_trial_balance,
)

router = APIRouter(prefix="/reports", tags=["Reports"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> uuid.UUID:
    tid, _ = authorize_module_and_permission(
        db,
        user_id=auth.user.id,
        tenant_id=require_active_tenant_id(auth),
        module_key="reports",
        permission=perm,
    )
    return tid


def _maybe_export(
    fmt: str | None, title: str, headers: list[str], rows: list[list[Any]], slug: str
) -> Response | None:
    if not fmt:
        return None
    if fmt == "csv":
        return Response(
            content=export_rows_csv(headers, rows),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{slug}.csv"'},
        )
    if fmt == "xlsx":
        return Response(
            content=export_rows_xlsx(title, headers, rows),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{slug}.xlsx"'},
        )
    if fmt == "pdf":
        return Response(
            content=export_rows_pdf(title, headers, rows),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{slug}.pdf"'},
        )
    return None


@router.get("/profit-loss")
def get_pnl(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    cost_centre: str | None = Query(default=None),
    export: str | None = Query(default=None, pattern="^(csv|xlsx|pdf)$"),
) -> Any:
    tid = _auth(db, auth, "reports:export" if export else "reports:read")
    data = get_profit_and_loss(
        db, tenant_id=tid, date_from=date_from, date_to=date_to, cost_centre=cost_centre
    )
    if export:
        rows = [["Revenue", r["code"], r["name"], r["amount"]] for r in data["revenue"]]
        rows += [["Expense", e["code"], e["name"], e["amount"]] for e in data["expenses"]]
        rows.append(["Net Income", "", "Net Income", data["net_income"]])
        return _maybe_export(
            export,
            "Profit and Loss Statement",
            ["Section", "Code", "Account", "Amount"],
            rows,
            "profit-loss",
        )
    return data


@router.get("/balance-sheet")
def get_bs(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    as_of: date | None = Query(default=None),
    export: str | None = Query(default=None, pattern="^(csv|xlsx|pdf)$"),
) -> Any:
    tid = _auth(db, auth, "reports:export" if export else "reports:read")
    data = get_balance_sheet(db, tenant_id=tid, as_of=as_of)
    if export:
        rows = [["Asset", r["code"], r["name"], r["amount"]] for r in data["assets"]]
        rows += [["Liability", r["code"], r["name"], r["amount"]] for r in data["liabilities"]]
        rows += [["Equity", r["code"], r["name"], r["amount"]] for r in data["equity"]]
        rows.append(["Equity", "CYE", "Current Year Earnings", data["current_year_earnings"]])
        return _maybe_export(
            export, "Balance Sheet", ["Section", "Code", "Account", "Amount"], rows, "balance-sheet"
        )
    return data


@router.get("/cash-flow")
def get_cf(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    export: str | None = Query(default=None, pattern="^(csv|xlsx|pdf)$"),
) -> Any:
    tid = _auth(db, auth, "reports:export" if export else "reports:read")
    data = get_cash_flow(db, tenant_id=tid, date_from=date_from, date_to=date_to)
    if export:
        rows = [
            [d["section"], d["source_module"], d["inflow"], d["outflow"], d["net"]]
            for d in data["details"]
        ]
        return _maybe_export(
            export,
            "Cash Flow Statement",
            ["Section", "Source", "Inflow", "Outflow", "Net"],
            rows,
            "cash-flow",
        )
    return data


@router.get("/general-ledger")
def get_gl(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    account_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    cost_centre: str | None = Query(default=None),
    export: str | None = Query(default=None, pattern="^(csv|xlsx|pdf)$"),
) -> Any:
    tid = _auth(db, auth, "reports:export" if export else "reports:read")
    data = get_general_ledger(
        db,
        tenant_id=tid,
        account_id=account_id,
        date_from=date_from,
        date_to=date_to,
        cost_centre=cost_centre,
    )
    if export:
        rows = [
            [
                e["entry_date"],
                e["journal_number"],
                e["account_code"],
                e["account_name"],
                e["description"],
                e["debit"],
                e["credit"],
            ]
            for e in data["entries"]
        ]
        return _maybe_export(
            export,
            "General Ledger",
            ["Date", "Journal", "Code", "Account", "Description", "Debit", "Credit"],
            rows,
            "general-ledger",
        )
    return data


@router.get("/trial-balance")
def get_tb_report(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    export: str | None = Query(default=None, pattern="^(csv|xlsx|pdf)$"),
) -> Any:
    tid = _auth(db, auth, "reports:export" if export else "reports:read")
    data = get_trial_balance(db, tenant_id=tid, date_from=date_from, date_to=date_to)
    if export:
        rows = [
            [a["code"], a["name"], a["account_type"], a["debit"], a["credit"], a["balance"]]
            for a in data["accounts"]
        ]
        return _maybe_export(
            export,
            "Trial Balance",
            ["Code", "Account", "Type", "Debit", "Credit", "Balance"],
            rows,
            "trial-balance",
        )
    return data


@router.get("/inventory-valuation")
def get_inv_val(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid = _auth(db, auth, "reports:read")
    return get_inventory_valuation_report(db, tid)
