"""Financial reporting engine computed strictly from posted double-entry journals."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounting.models import ChartOfAccount, JournalEntry, JournalLine
from app.core.money import ZERO, round_money
from app.inventory.models import InventoryBalance, Product

_POSTED_STATES = ("posted", "reversed")


def _account_totals(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    account_types: tuple[str, ...] | None = None,
    account_id: uuid.UUID | None = None,
    cost_centre: str | None = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(
            ChartOfAccount.id,
            ChartOfAccount.code,
            ChartOfAccount.name,
            ChartOfAccount.account_type,
            ChartOfAccount.normal_balance,
            func.coalesce(func.sum(JournalLine.debit), 0),
            func.coalesce(func.sum(JournalLine.credit), 0),
        )
        .join(JournalLine, JournalLine.account_id == ChartOfAccount.id)
        .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where(
            JournalEntry.tenant_id == tenant_id,
            JournalEntry.status.in_(_POSTED_STATES),
        )
    )
    if date_from:
        stmt = stmt.where(JournalEntry.entry_date >= date_from)
    if date_to:
        stmt = stmt.where(JournalEntry.entry_date <= date_to)
    if account_types:
        stmt = stmt.where(ChartOfAccount.account_type.in_(account_types))
    if account_id:
        stmt = stmt.where(ChartOfAccount.id == account_id)
    if cost_centre:
        stmt = stmt.where(JournalLine.cost_centre == cost_centre)

    rows = session.execute(
        stmt.group_by(
            ChartOfAccount.id,
            ChartOfAccount.code,
            ChartOfAccount.name,
            ChartOfAccount.account_type,
            ChartOfAccount.normal_balance,
        ).order_by(ChartOfAccount.code.asc())
    ).all()

    out: list[dict[str, Any]] = []
    for aid, code, name, atype, nbal, dr_raw, cr_raw in rows:
        dr = round_money(Decimal(str(dr_raw)))
        cr = round_money(Decimal(str(cr_raw)))
        net = round_money(dr - cr) if nbal == "debit" else round_money(cr - dr)
        out.append(
            {
                "account_id": str(aid),
                "code": code,
                "name": name,
                "account_type": atype,
                "normal_balance": nbal,
                "debit": dr,
                "credit": cr,
                "balance": net,
            }
        )
    return out


def get_general_ledger(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    account_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    cost_centre: str | None = None,
) -> dict[str, Any]:
    stmt = (
        select(
            JournalEntry.id,
            JournalEntry.journal_number,
            JournalEntry.entry_date,
            JournalEntry.description,
            JournalEntry.source_module,
            JournalEntry.status,
            ChartOfAccount.code,
            ChartOfAccount.name,
            JournalLine.debit,
            JournalLine.credit,
            JournalLine.description,
            JournalLine.cost_centre,
        )
        .join(JournalLine, JournalLine.journal_entry_id == JournalEntry.id)
        .join(ChartOfAccount, ChartOfAccount.id == JournalLine.account_id)
        .where(
            JournalEntry.tenant_id == tenant_id,
            JournalEntry.status.in_(_POSTED_STATES),
        )
    )
    if account_id:
        stmt = stmt.where(ChartOfAccount.id == account_id)
    if date_from:
        stmt = stmt.where(JournalEntry.entry_date >= date_from)
    if date_to:
        stmt = stmt.where(JournalEntry.entry_date <= date_to)
    if cost_centre:
        stmt = stmt.where(JournalLine.cost_centre == cost_centre)

    rows = session.execute(
        stmt.order_by(JournalEntry.entry_date.asc(), JournalEntry.created_at.asc())
    ).all()

    running = ZERO
    entries: list[dict[str, Any]] = []
    tot_dr = ZERO
    tot_cr = ZERO
    for row in rows:
        vals: tuple[Any, ...] = tuple(row)
        jid, jnum, edate, jdesc = vals[0], vals[1], vals[2], vals[3]
        smod, jstat, acode, aname = vals[4], vals[5], vals[6], vals[7]
        dr, cr, ldesc, cc = vals[8], vals[9], vals[10], vals[11]
        d = round_money(Decimal(str(dr)))
        c = round_money(Decimal(str(cr)))
        tot_dr += d
        tot_cr += c
        running = round_money(running + d - c)
        entries.append(
            {
                "journal_id": str(jid),
                "journal_number": jnum,
                "entry_date": edate.isoformat(),
                "description": ldesc or jdesc,
                "source_module": smod,
                "status": jstat,
                "account_code": acode,
                "account_name": aname,
                "debit": str(d),
                "credit": str(c),
                "running_balance": str(running),
                "cost_centre": cc,
            }
        )
    return {
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "total_debit": str(round_money(tot_dr)),
        "total_credit": str(round_money(tot_cr)),
        "entries": entries,
    }


def get_trial_balance(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    rows = _account_totals(session, tenant_id=tenant_id, date_from=date_from, date_to=date_to)
    tot_dr = round_money(sum((r["debit"] for r in rows), ZERO))
    tot_cr = round_money(sum((r["credit"] for r in rows), ZERO))
    return {
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "total_debit": str(tot_dr),
        "total_credit": str(tot_cr),
        "is_balanced": tot_dr == tot_cr,
        "accounts": [
            {
                "account_id": r["account_id"],
                "code": r["code"],
                "name": r["name"],
                "account_type": r["account_type"],
                "debit": str(r["debit"]),
                "credit": str(r["credit"]),
                "balance": str(r["balance"]),
            }
            for r in rows
        ],
    }


def get_profit_and_loss(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    cost_centre: str | None = None,
) -> dict[str, Any]:
    rows = _account_totals(
        session,
        tenant_id=tenant_id,
        date_from=date_from,
        date_to=date_to,
        account_types=("revenue", "expense"),
        cost_centre=cost_centre,
    )
    revenues: list[dict[str, str]] = []
    expenses: list[dict[str, str]] = []
    tot_rev = ZERO
    tot_exp = ZERO

    for r in rows:
        if r["account_type"] == "revenue":
            # Contra-revenue (4020) reduces revenue
            amt = round_money(r["credit"] - r["debit"])
            tot_rev += amt
            revenues.append({"code": r["code"], "name": r["name"], "amount": str(amt)})
        else:
            amt = round_money(r["debit"] - r["credit"])
            tot_exp += amt
            expenses.append({"code": r["code"], "name": r["name"], "amount": str(amt)})

    tot_rev = round_money(tot_rev)
    tot_exp = round_money(tot_exp)
    net_income = round_money(tot_rev - tot_exp)
    return {
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "total_revenue": str(tot_rev),
        "total_expense": str(tot_exp),
        "net_income": str(net_income),
        "revenue": revenues,
        "expenses": expenses,
    }


def get_balance_sheet(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    as_of: date | None = None,
) -> dict[str, Any]:
    rows = _account_totals(
        session,
        tenant_id=tenant_id,
        date_to=as_of,
        account_types=("asset", "liability", "equity"),
    )
    pnl = get_profit_and_loss(session, tenant_id=tenant_id, date_to=as_of)
    current_earnings = Decimal(pnl["net_income"])

    assets: list[dict[str, str]] = []
    liabilities: list[dict[str, str]] = []
    equity: list[dict[str, str]] = []
    tot_assets = ZERO
    tot_liab = ZERO
    tot_eq = ZERO

    for r in rows:
        if r["account_type"] == "asset":
            amt = round_money(r["debit"] - r["credit"])
            tot_assets += amt
            assets.append({"code": r["code"], "name": r["name"], "amount": str(amt)})
        elif r["account_type"] == "liability":
            amt = round_money(r["credit"] - r["debit"])
            tot_liab += amt
            liabilities.append({"code": r["code"], "name": r["name"], "amount": str(amt)})
        else:
            amt = round_money(r["credit"] - r["debit"])
            tot_eq += amt
            equity.append({"code": r["code"], "name": r["name"], "amount": str(amt)})

    tot_assets = round_money(tot_assets)
    tot_liab = round_money(tot_liab)
    tot_eq_with_earnings = round_money(tot_eq + current_earnings)
    total_l_plus_e = round_money(tot_liab + tot_eq_with_earnings)
    return {
        "as_of": as_of.isoformat() if as_of else date.today().isoformat(),
        "total_assets": str(tot_assets),
        "total_liabilities": str(tot_liab),
        "total_equity": str(tot_eq_with_earnings),
        "current_year_earnings": str(round_money(current_earnings)),
        "total_liabilities_and_equity": str(total_l_plus_e),
        "is_balanced": tot_assets == total_l_plus_e,
        "assets": assets,
        "liabilities": liabilities,
        "equity": equity,
    }


def get_cash_flow(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    stmt = (
        select(
            JournalEntry.source_module,
            func.coalesce(func.sum(JournalLine.debit), 0),
            func.coalesce(func.sum(JournalLine.credit), 0),
        )
        .join(JournalLine, JournalLine.journal_entry_id == JournalEntry.id)
        .join(ChartOfAccount, ChartOfAccount.id == JournalLine.account_id)
        .where(
            JournalEntry.tenant_id == tenant_id,
            JournalEntry.status.in_(_POSTED_STATES),
            ChartOfAccount.code.in_(("1000", "1010")),
        )
    )
    if date_from:
        stmt = stmt.where(JournalEntry.entry_date >= date_from)
    if date_to:
        stmt = stmt.where(JournalEntry.entry_date <= date_to)
    rows = session.execute(stmt.group_by(JournalEntry.source_module)).all()

    operating = ZERO
    investing = ZERO
    financing = ZERO
    details: list[dict[str, str]] = []
    for smod, dr_raw, cr_raw in rows:
        inflow = round_money(Decimal(str(dr_raw)))
        outflow = round_money(Decimal(str(cr_raw)))
        net = round_money(inflow - outflow)
        if smod in ("fixed_assets",):
            investing += net
            section = "investing"
        elif smod in ("year_end_closing", "equity", "loan"):
            financing += net
            section = "financing"
        else:
            operating += net
            section = "operating"
        details.append(
            {
                "source_module": smod,
                "section": section,
                "inflow": str(inflow),
                "outflow": str(outflow),
                "net": str(net),
            }
        )

    net_change = round_money(operating + investing + financing)
    return {
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "operating_cash_flow": str(round_money(operating)),
        "investing_cash_flow": str(round_money(investing)),
        "financing_cash_flow": str(round_money(financing)),
        "net_cash_change": str(net_change),
        "details": details,
    }


def get_inventory_valuation_report(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    rows = session.execute(
        select(
            Product.sku,
            Product.name,
            Product.costing_method,
            func.coalesce(func.sum(InventoryBalance.on_hand_qty), 0),
            func.coalesce(
                func.sum(InventoryBalance.on_hand_qty * InventoryBalance.avg_unit_cost), 0
            ),
        )
        .join(InventoryBalance, InventoryBalance.product_id == Product.id)
        .where(Product.tenant_id == tenant_id)
        .group_by(Product.id, Product.sku, Product.name, Product.costing_method)
        .order_by(Product.name.asc())
    ).all()
    items = []
    tot_val = ZERO
    for sku, name, method, qty, val in rows:
        v = round_money(Decimal(str(val)))
        tot_val += v
        items.append(
            {
                "sku": sku,
                "name": name,
                "costing_method": method,
                "on_hand_qty": str(round_money(Decimal(str(qty)))),
                "stock_value": str(v),
            }
        )
    cogs_rows = _account_totals(session, tenant_id=tenant_id, account_types=("expense",))
    cogs = sum((r["balance"] for r in cogs_rows if r["code"] == "5000"), ZERO)
    return {
        "total_inventory_value": str(round_money(tot_val)),
        "cogs_posted": str(round_money(cogs)),
        "items": items,
    }


# ---------------------------------------------------------------------------
# Export Helpers (CSV, Excel, PDF)
# ---------------------------------------------------------------------------


def export_rows_csv(headers: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def export_rows_xlsx(title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = title[:31]
    ws.append(headers)
    for row in rows:
        ws.append([str(c) for c in row])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_rows_pdf(title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )
    styles = getSampleStyleSheet()
    elems: list[Any] = [Paragraph(f"<b>{title}</b>", styles["Title"]), Spacer(1, 5 * mm)]
    data = [headers, *[[str(c) for c in r] for r in rows]]
    tbl = Table(data, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F4C5C")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1")),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elems.append(tbl)
    doc.build(elems)
    return buf.getvalue()
