"""Real-time database-backed ERP dashboard analytics (zero mock figures)."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.business.models import BusinessSettings
from app.core.money import fmt_money
from app.crm.models import Customer, Supplier
from app.expenses.models import Expense, ExpenseCategory
from app.inventory.models import InventoryBalance, Product, ProductCategory
from app.purchases.models import PurchaseDocument
from app.sales.models import Order, SalesDocument, SalesDocumentItem


def resolve_date_range(
    preset: str | None, date_from: date | None, date_to: date | None
) -> tuple[date, date]:
    today = date.today()
    if preset == "today":
        return today, today
    if preset == "yesterday":
        y = today - timedelta(days=1)
        return y, y
    if preset == "last_7_days":
        return today - timedelta(days=6), today
    if preset == "last_30_days":
        return today - timedelta(days=29), today
    if preset == "this_month":
        return today.replace(day=1), today
    if preset == "previous_month":
        first_this = today.replace(day=1)
        last_prev = first_this - timedelta(days=1)
        return last_prev.replace(day=1), last_prev
    if date_from and date_to:
        return date_from, date_to
    return today - timedelta(days=29), today


def get_dashboard_summary(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    preset: str | None = "last_30_days",
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    start_d, end_d = resolve_date_range(preset, date_from, date_to)
    today = date.today()
    month_start = today.replace(day=1)

    currency = (
        session.execute(
            select(BusinessSettings.currency).where(BusinessSettings.tenant_id == tenant_id)
        ).scalar_one_or_none()
        or "NPR"
    )

    active_sale_statuses = ("confirmed", "partially_paid", "paid")
    total_sales = session.execute(
        select(func.coalesce(func.sum(SalesDocument.grand_total), 0)).where(
            SalesDocument.tenant_id == tenant_id,
            SalesDocument.status.in_(active_sale_statuses),
            SalesDocument.document_date.between(start_d, end_d),
        )
    ).scalar_one()
    todays_sales = session.execute(
        select(func.coalesce(func.sum(SalesDocument.grand_total), 0)).where(
            SalesDocument.tenant_id == tenant_id,
            SalesDocument.status.in_(active_sale_statuses),
            SalesDocument.document_date == today,
        )
    ).scalar_one()
    monthly_sales = session.execute(
        select(func.coalesce(func.sum(SalesDocument.grand_total), 0)).where(
            SalesDocument.tenant_id == tenant_id,
            SalesDocument.status.in_(active_sale_statuses),
            SalesDocument.document_date >= month_start,
        )
    ).scalar_one()

    total_purchases = session.execute(
        select(func.coalesce(func.sum(PurchaseDocument.grand_total), 0)).where(
            PurchaseDocument.tenant_id == tenant_id,
            PurchaseDocument.status != "cancelled",
            PurchaseDocument.document_date.between(start_d, end_d),
        )
    ).scalar_one()

    cust_outstanding_docs = session.execute(
        select(func.coalesce(func.sum(SalesDocument.balance_due), 0)).where(
            SalesDocument.tenant_id == tenant_id,
            SalesDocument.status.in_(("confirmed", "partially_paid")),
        )
    ).scalar_one()
    cust_opening = session.execute(
        select(func.coalesce(func.sum(Customer.opening_balance), 0)).where(
            Customer.tenant_id == tenant_id
        )
    ).scalar_one()

    supp_outstanding_docs = session.execute(
        select(func.coalesce(func.sum(PurchaseDocument.balance_due), 0)).where(
            PurchaseDocument.tenant_id == tenant_id,
            PurchaseDocument.status.in_(("confirmed", "partially_received", "received")),
        )
    ).scalar_one()
    supp_opening = session.execute(
        select(func.coalesce(func.sum(Supplier.opening_balance), 0)).where(
            Supplier.tenant_id == tenant_id
        )
    ).scalar_one()

    total_expenses = session.execute(
        select(func.coalesce(func.sum(Expense.total_amount), 0)).where(
            Expense.tenant_id == tenant_id,
            Expense.status != "rejected",
            Expense.expense_date.between(start_d, end_d),
        )
    ).scalar_one()

    inventory_valuation = session.execute(
        select(
            func.coalesce(
                func.sum(InventoryBalance.on_hand_qty * InventoryBalance.avg_unit_cost), 0
            )
        ).where(InventoryBalance.tenant_id == tenant_id)
    ).scalar_one()

    low_stock_count = session.execute(
        select(func.count(InventoryBalance.id))
        .join(Product, Product.id == InventoryBalance.product_id)
        .where(
            InventoryBalance.tenant_id == tenant_id,
            InventoryBalance.on_hand_qty > 0,
            InventoryBalance.on_hand_qty <= Product.min_stock_level,
        )
    ).scalar_one()

    out_of_stock_count = session.execute(
        select(func.count(InventoryBalance.id)).where(
            InventoryBalance.tenant_id == tenant_id,
            InventoryBalance.on_hand_qty <= 0,
        )
    ).scalar_one()

    customer_count = session.execute(
        select(func.count(Customer.id)).where(Customer.tenant_id == tenant_id)
    ).scalar_one()
    supplier_count = session.execute(
        select(func.count(Supplier.id)).where(Supplier.tenant_id == tenant_id)
    ).scalar_one()
    pending_orders = session.execute(
        select(func.count(Order.id)).where(
            Order.tenant_id == tenant_id,
            Order.status.in_(("draft", "confirmed", "processing")),
        )
    ).scalar_one()

    recent_sales = (
        session.execute(
            select(SalesDocument)
            .where(SalesDocument.tenant_id == tenant_id)
            .order_by(SalesDocument.created_at.desc())
            .limit(8)
        )
        .scalars()
        .all()
    )
    recent_tx = [
        {
            "id": str(s.id),
            "type": s.document_type,
            "number": s.document_number,
            "date": s.document_date.isoformat(),
            "amount": fmt_money(s.grand_total),
            "status": s.status,
        }
        for s in recent_sales
    ]

    return {
        "currency": currency,
        "date_from": start_d.isoformat(),
        "date_to": end_d.isoformat(),
        "total_sales": fmt_money(Decimal(str(total_sales))),
        "todays_sales": fmt_money(Decimal(str(todays_sales))),
        "monthly_sales": fmt_money(Decimal(str(monthly_sales))),
        "total_purchases": fmt_money(Decimal(str(total_purchases))),
        "outstanding_customer_balance": fmt_money(
            Decimal(str(cust_outstanding_docs)) + Decimal(str(cust_opening))
        ),
        "outstanding_supplier_balance": fmt_money(
            Decimal(str(supp_outstanding_docs)) + Decimal(str(supp_opening))
        ),
        "total_expenses": fmt_money(Decimal(str(total_expenses))),
        "inventory_valuation": fmt_money(Decimal(str(inventory_valuation))),
        "low_stock_count": int(low_stock_count),
        "out_of_stock_count": int(out_of_stock_count),
        "total_customers": int(customer_count),
        "total_suppliers": int(supplier_count),
        "pending_orders": int(pending_orders),
        "recent_transactions": recent_tx,
    }


def get_sales_analytics(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    preset: str | None = "last_30_days",
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    start_d, end_d = resolve_date_range(preset, date_from, date_to)
    trend_rows = session.execute(
        select(
            SalesDocument.document_date,
            func.coalesce(func.sum(SalesDocument.grand_total), 0),
        )
        .where(
            SalesDocument.tenant_id == tenant_id,
            SalesDocument.status.in_(("confirmed", "partially_paid", "paid")),
            SalesDocument.document_date.between(start_d, end_d),
        )
        .group_by(SalesDocument.document_date)
        .order_by(SalesDocument.document_date.asc())
    ).all()

    top_rows = session.execute(
        select(
            SalesDocumentItem.product_name_snapshot,
            func.coalesce(func.sum(SalesDocumentItem.quantity), 0),
            func.coalesce(func.sum(SalesDocumentItem.line_total), 0),
        )
        .join(SalesDocument, SalesDocument.id == SalesDocumentItem.sales_document_id)
        .where(
            SalesDocumentItem.tenant_id == tenant_id,
            SalesDocument.status.in_(("confirmed", "partially_paid", "paid")),
            SalesDocument.document_date.between(start_d, end_d),
        )
        .group_by(SalesDocumentItem.product_name_snapshot)
        .order_by(func.sum(SalesDocumentItem.line_total).desc())
        .limit(8)
    ).all()

    return {
        "trend": [
            {"date": d.isoformat(), "amount": float(Decimal(str(total)))} for d, total in trend_rows
        ],
        "top_products": [
            {
                "name": name,
                "quantity": float(Decimal(str(qty))),
                "revenue": float(Decimal(str(rev))),
            }
            for name, qty, rev in top_rows
        ],
    }


def get_purchase_analytics(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    preset: str | None = "last_30_days",
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    start_d, end_d = resolve_date_range(preset, date_from, date_to)
    rows = session.execute(
        select(
            PurchaseDocument.document_date,
            func.coalesce(func.sum(PurchaseDocument.grand_total), 0),
        )
        .where(
            PurchaseDocument.tenant_id == tenant_id,
            PurchaseDocument.status != "cancelled",
            PurchaseDocument.document_date.between(start_d, end_d),
        )
        .group_by(PurchaseDocument.document_date)
        .order_by(PurchaseDocument.document_date.asc())
    ).all()
    return {
        "trend": [
            {"date": d.isoformat(), "amount": float(Decimal(str(total)))} for d, total in rows
        ]
    }


def get_inventory_analytics(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    dist_rows = session.execute(
        select(
            ProductCategory.name,
            func.coalesce(
                func.sum(InventoryBalance.on_hand_qty * InventoryBalance.avg_unit_cost), 0
            ),
        )
        .join(Product, Product.id == InventoryBalance.product_id)
        .outerjoin(ProductCategory, ProductCategory.id == Product.category_id)
        .where(InventoryBalance.tenant_id == tenant_id)
        .group_by(ProductCategory.name)
    ).all()
    return {
        "distribution": [
            {"category": cat or "Uncategorized", "value": float(Decimal(str(val)))}
            for cat, val in dist_rows
        ]
    }


def get_expense_analytics(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    preset: str | None = "last_30_days",
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    start_d, end_d = resolve_date_range(preset, date_from, date_to)
    by_cat = session.execute(
        select(
            ExpenseCategory.name,
            func.coalesce(func.sum(Expense.total_amount), 0),
        )
        .outerjoin(ExpenseCategory, ExpenseCategory.id == Expense.category_id)
        .where(
            Expense.tenant_id == tenant_id,
            Expense.status != "rejected",
            Expense.expense_date.between(start_d, end_d),
        )
        .group_by(ExpenseCategory.name)
    ).all()
    trend = session.execute(
        select(Expense.expense_date, func.coalesce(func.sum(Expense.total_amount), 0))
        .where(
            Expense.tenant_id == tenant_id,
            Expense.status != "rejected",
            Expense.expense_date.between(start_d, end_d),
        )
        .group_by(Expense.expense_date)
        .order_by(Expense.expense_date.asc())
    ).all()
    return {
        "by_category": [
            {"category": c or "General", "amount": float(Decimal(str(amt)))} for c, amt in by_cat
        ],
        "trend": [{"date": d.isoformat(), "amount": float(Decimal(str(amt)))} for d, amt in trend],
    }
