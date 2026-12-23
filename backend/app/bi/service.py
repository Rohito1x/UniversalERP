"""Phase 12 Business Intelligence, Data Warehouse ETL, Forecasting, Alerts & AI Insights.

Reconciles authoritative financial figures from Phases 5-11 tables without
creating any competing accounting engine. Strict Decimal math throughout.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounting.models import CustomerPayment, SupplierBill
from app.bi.ai_adapter import DeterministicSummaryAdapter, parse_nl_analytics_intent
from app.bi.models import (
    BiAnalyticsAuditLog,
    BiDataLineageRecord,
    BiDataPipelineRun,
    BiDataQualityResult,
    BiFactDailyFinancial,
    BiFactInventorySnapshot,
    BiFactSalesSummary,
    BiForecastResult,
    BiForecastRun,
    BiKpiDefinition,
    BiKpiSnapshot,
    BiReportDefinition,
)
from app.core.erp_deps import has_erp_permission
from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.crm.engagement_models import CrmLead, CrmMarketingCampaign, CrmOpportunity
from app.crm.models import Customer, Supplier
from app.expenses.models import Expense
from app.hr.models import Employee
from app.inventory.models import InventoryBalance
from app.projects.models import PmProject, PmProjectCostRecord
from app.purchases.models import PurchaseDocument
from app.sales.models import SalesDocument

APPROVED_DATASETS: dict[str, dict[str, Any]] = {
    "executive": {"permission": "bi:executive", "domain": "executive"},
    "financials": {"permission": "bi:finance", "domain": "finance"},
    "sales": {"permission": "bi:sales", "domain": "sales"},
    "customers": {"permission": "bi:sales", "domain": "crm"},
    "inventory": {"permission": "bi:inventory", "domain": "inventory"},
    "procurement": {"permission": "bi:inventory", "domain": "scm"},
    "hr": {"permission": "bi:hr", "domain": "hr"},
    "projects": {"permission": "bi:projects", "domain": "projects"},
}

ALLOWED_KPI_CALC_KEYS = frozenset(
    {
        "total_revenue",
        "total_expenses",
        "net_profit",
        "inventory_valuation",
        "customer_count",
        "active_employees",
        "open_pipeline_value",
        "active_projects",
    }
)


# ---------------------------------------------------------------------------
# Pure Statistical & Multi-Currency Helpers (unit-testable)
# ---------------------------------------------------------------------------


def convert_currency(amount: Decimal, rate: Decimal) -> Decimal:
    """Convert monetary amount using explicit positive effective-dated FX rate."""
    if rate <= ZERO:
        raise ValueError("Exchange rate must be positive.")
    return round_money(Decimal(str(amount)) * Decimal(str(rate)))


def forecast_moving_average(
    history: list[Decimal], *, window: int = 3, horizon: int = 3
) -> tuple[list[dict[str, str]], Decimal]:
    """Transparent moving-average forecast + holdout MAE evaluation."""
    clean = [Decimal(str(v)) for v in history]
    if not clean:
        return [], ZERO
    w = max(1, min(window, len(clean)))
    avg = round_money(sum(clean[-w:], ZERO) / Decimal(w))
    # Simple one-step holdout MAE on available history
    errs: list[Decimal] = []
    for i in range(w, len(clean)):
        pred_i = sum(clean[i - w : i], ZERO) / Decimal(w)
        errs.append(abs(clean[i] - pred_i))
    mae = round_money(sum(errs, ZERO) / Decimal(len(errs))) if errs else ZERO
    margin = round_money(mae if mae > ZERO else avg * Decimal("0.10"))
    results = [
        {
            "period_index": str(step),
            "predicted": str(avg),
            "lower_bound": str(max(ZERO, round_money(avg - margin))),
            "upper_bound": str(round_money(avg + margin)),
        }
        for step in range(1, horizon + 1)
    ]
    return results, mae


def evaluate_alert_threshold(value: Decimal, operator: str, threshold: Decimal) -> bool:
    if operator == "gt":
        return value > threshold
    if operator == "gte":
        return value >= threshold
    if operator == "lt":
        return value < threshold
    if operator == "lte":
        return value <= threshold
    return False


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class KpiCreate(BaseModel):
    kpi_code: str = Field(..., min_length=2, max_length=48)
    name: str = Field(..., min_length=2, max_length=160)
    category: str = "financial"
    unit: str = "NPR"
    calc_key: str
    frequency: str = "monthly"
    target_value: Decimal = Field(default=Decimal("0"))


class ReportCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    dataset_key: str
    chart_type: str = "bar"
    dimensions: list[str] = Field(default_factory=list)
    measures: list[str] = Field(default_factory=list)
    filters_json: dict[str, Any] = Field(default_factory=dict)


class DashboardCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    scope: str = Field(default="personal", pattern="^(personal|department|executive|tenant)$")
    is_default: bool = False


class AlertRuleCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    metric_key: str
    operator: str = Field(default="gt", pattern="^(gt|gte|lt|lte)$")
    threshold_value: Decimal
    severity: str = Field(default="warning", pattern="^(info|warning|critical)$")


class FxRateCreate(BaseModel):
    from_currency: str = Field(..., min_length=3, max_length=8)
    to_currency: str = Field(..., min_length=3, max_length=8)
    rate: Decimal = Field(..., gt=0)
    source: str = "manual"
    effective_date: date | None = None


class AiAskIn(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)


# ---------------------------------------------------------------------------
# Domain Analytics Readers (Authoritative ERP Sources)
# ---------------------------------------------------------------------------


def _sum_dec(val: Any) -> Decimal:
    return round_money(Decimal(str(val or 0)))


def get_domain_metrics(session: Session, tenant_id: uuid.UUID, dataset_key: str) -> dict[str, Any]:
    if dataset_key == "financials":
        rev = _sum_dec(
            session.scalar(
                select(func.coalesce(func.sum(SalesDocument.grand_total), 0)).where(
                    SalesDocument.tenant_id == tenant_id,
                    SalesDocument.status.notin_(("draft", "cancelled")),
                )
            )
        )
        exp = _sum_dec(
            session.scalar(
                select(func.coalesce(func.sum(Expense.total_amount), 0)).where(
                    Expense.tenant_id == tenant_id, Expense.status != "rejected"
                )
            )
        )
        purch = _sum_dec(
            session.scalar(
                select(func.coalesce(func.sum(PurchaseDocument.grand_total), 0)).where(
                    PurchaseDocument.tenant_id == tenant_id,
                    PurchaseDocument.status.notin_(("draft", "cancelled")),
                )
            )
        )
        ap_due = _sum_dec(
            session.scalar(
                select(func.coalesce(func.sum(SupplierBill.balance_due), 0)).where(
                    SupplierBill.tenant_id == tenant_id, SupplierBill.status != "cancelled"
                )
            )
        )
        cash_in = _sum_dec(
            session.scalar(
                select(func.coalesce(func.sum(CustomerPayment.amount), 0)).where(
                    CustomerPayment.tenant_id == tenant_id, CustomerPayment.status == "posted"
                )
            )
        )
        return {
            "total_revenue": str(rev),
            "total_expenses": str(exp),
            "total_purchases": str(purch),
            "net_profit_estimate": str(round_money(rev - exp - purch)),
            "outstanding_payables": str(ap_due),
            "cash_inflows": str(cash_in),
            "data_type": "actual_authoritative_erp",
        }
    if dataset_key == "sales":
        cnt = int(
            session.scalar(
                select(func.count(SalesDocument.id)).where(
                    SalesDocument.tenant_id == tenant_id,
                    SalesDocument.status.notin_(("draft", "cancelled")),
                )
            )
            or 0
        )
        rev = _sum_dec(
            session.scalar(
                select(func.coalesce(func.sum(SalesDocument.grand_total), 0)).where(
                    SalesDocument.tenant_id == tenant_id,
                    SalesDocument.status.notin_(("draft", "cancelled")),
                )
            )
        )
        pipe = _sum_dec(
            session.scalar(
                select(func.coalesce(func.sum(CrmOpportunity.weighted_value), 0)).where(
                    CrmOpportunity.tenant_id == tenant_id, CrmOpportunity.status == "open"
                )
            )
        )
        return {
            "order_count": cnt,
            "total_sales": str(rev),
            "average_order_value": str(round_money(rev / Decimal(cnt))) if cnt else "0.0000",
            "weighted_pipeline": str(pipe),
        }
    if dataset_key == "customers":
        total = int(
            session.scalar(select(func.count(Customer.id)).where(Customer.tenant_id == tenant_id))
            or 0
        )
        leads = int(
            session.scalar(select(func.count(CrmLead.id)).where(CrmLead.tenant_id == tenant_id))
            or 0
        )
        camps = int(
            session.scalar(
                select(func.count(CrmMarketingCampaign.id)).where(
                    CrmMarketingCampaign.tenant_id == tenant_id
                )
            )
            or 0
        )
        return {"total_customers": total, "total_leads": leads, "marketing_campaigns": camps}
    if dataset_key == "inventory":
        val = _sum_dec(
            session.scalar(
                select(
                    func.coalesce(
                        func.sum(InventoryBalance.on_hand_qty * InventoryBalance.avg_unit_cost), 0
                    )
                ).where(InventoryBalance.tenant_id == tenant_id)
            )
        )
        skus = int(
            session.scalar(
                select(func.count(InventoryBalance.id)).where(
                    InventoryBalance.tenant_id == tenant_id
                )
            )
            or 0
        )
        return {"inventory_valuation": str(val), "tracked_balances": skus}
    if dataset_key == "procurement":
        supps = int(
            session.scalar(select(func.count(Supplier.id)).where(Supplier.tenant_id == tenant_id))
            or 0
        )
        spend = _sum_dec(
            session.scalar(
                select(func.coalesce(func.sum(PurchaseDocument.grand_total), 0)).where(
                    PurchaseDocument.tenant_id == tenant_id,
                    PurchaseDocument.status.notin_(("draft", "cancelled")),
                )
            )
        )
        return {"total_suppliers": supps, "procurement_spend": str(spend)}
    if dataset_key == "hr":
        headcount = int(
            session.scalar(
                select(func.count(Employee.id)).where(
                    Employee.tenant_id == tenant_id, Employee.status == "active"
                )
            )
            or 0
        )
        return {"active_employees": headcount, "note": "Individual salaries restricted by RBAC."}
    if dataset_key == "projects":
        total = int(
            session.scalar(select(func.count(PmProject.id)).where(PmProject.tenant_id == tenant_id))
            or 0
        )
        costs = _sum_dec(
            session.scalar(
                select(func.coalesce(func.sum(PmProjectCostRecord.amount), 0)).where(
                    PmProjectCostRecord.tenant_id == tenant_id
                )
            )
        )
        return {"total_projects": total, "actual_project_costs": str(costs)}
    # executive overview combining safe summary metrics
    return {
        **get_domain_metrics(session, tenant_id, "financials"),
        **get_domain_metrics(session, tenant_id, "inventory"),
        **get_domain_metrics(session, tenant_id, "customers"),
        **get_domain_metrics(session, tenant_id, "projects"),
    }


def _audit(
    session: Session,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    dataset_key: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        BiAnalyticsAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action=action,
            dataset_key=dataset_key,
            details=details or {},
        )
    )


# ---------------------------------------------------------------------------
# ETL Pipeline, Data Lineage & Quality Validation
# ---------------------------------------------------------------------------


def run_bi_etl_pipeline(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID | None = None
) -> BiDataPipelineRun:
    """Refresh warehouse fact tables idempotently with lineage & quality checks."""
    run = BiDataPipelineRun(
        tenant_id=tenant_id, pipeline_key="erp_daily_warehouse_refresh", status="running"
    )
    session.add(run)
    session.flush()
    today = date.today()
    rows_processed = 0

    fin = get_domain_metrics(session, tenant_id, "financials")
    fact_fin = session.execute(
        select(BiFactDailyFinancial).where(
            BiFactDailyFinancial.tenant_id == tenant_id,
            BiFactDailyFinancial.fact_date == today,
            BiFactDailyFinancial.currency == "NPR",
        )
    ).scalar_one_or_none()
    if fact_fin is None:
        fact_fin = BiFactDailyFinancial(tenant_id=tenant_id, fact_date=today, currency="NPR")
        session.add(fact_fin)
    fact_fin.revenue_total = Decimal(fin["total_revenue"])
    fact_fin.expense_total = Decimal(fin["total_expenses"])
    fact_fin.purchase_total = Decimal(fin["total_purchases"])
    fact_fin.net_profit = Decimal(fin["net_profit_estimate"])
    fact_fin.refreshed_at = datetime.now(tz=UTC)
    rows_processed += 1

    sal = get_domain_metrics(session, tenant_id, "sales")
    fact_sal = session.execute(
        select(BiFactSalesSummary).where(
            BiFactSalesSummary.tenant_id == tenant_id, BiFactSalesSummary.fact_date == today
        )
    ).scalar_one_or_none()
    if fact_sal is None:
        fact_sal = BiFactSalesSummary(tenant_id=tenant_id, fact_date=today)
        session.add(fact_sal)
    fact_sal.order_count = int(sal["order_count"])
    fact_sal.gross_sales = Decimal(sal["total_sales"])
    rows_processed += 1

    inv = get_domain_metrics(session, tenant_id, "inventory")
    fact_inv = session.execute(
        select(BiFactInventorySnapshot).where(
            BiFactInventorySnapshot.tenant_id == tenant_id,
            BiFactInventorySnapshot.snapshot_date == today,
        )
    ).scalar_one_or_none()
    if fact_inv is None:
        fact_inv = BiFactInventorySnapshot(tenant_id=tenant_id, snapshot_date=today)
        session.add(fact_inv)
    fact_inv.total_valuation = Decimal(inv["inventory_valuation"])
    fact_inv.total_skus = int(inv["tracked_balances"])
    rows_processed += 1

    for src, tgt in (
        ("sales_documents", "bi_fact_sales_summary"),
        ("expenses", "bi_fact_daily_financials"),
        ("inventory_balances", "bi_fact_inventory_snapshots"),
    ):
        session.add(
            BiDataLineageRecord(
                tenant_id=tenant_id, source_table=src, target_table=tgt, run_id=run.id, row_count=1
            )
        )
    session.add(
        BiDataQualityResult(
            tenant_id=tenant_id,
            run_id=run.id,
            check_name="non_negative_revenue_and_inventory",
            passed=(fact_fin.revenue_total >= ZERO and fact_inv.total_valuation >= ZERO),
            details="Verified non-negative authoritative ERP totals.",
        )
    )
    run.rows_processed = rows_processed
    run.status = "completed"
    run.completed_at = datetime.now(tz=UTC)
    _audit(
        session, tenant_id, actor_user_id, "etl.completed", "warehouse", {"rows": rows_processed}
    )
    session.flush()
    session.refresh(run)
    session.commit()
    return run


# ---------------------------------------------------------------------------
# KPI Engine, Reports, Forecasting, Alerts & Safe AI Insights
# ---------------------------------------------------------------------------


def create_kpi(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: KpiCreate
) -> BiKpiDefinition:
    if payload.calc_key not in ALLOWED_KPI_CALC_KEYS:
        raise AppError(
            code="INVALID_KPI_CALC",
            message=f"Unsupported KPI calc_key '{payload.calc_key}'.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    kpi = BiKpiDefinition(
        tenant_id=tenant_id,
        kpi_code=payload.kpi_code.strip().upper(),
        name=payload.name.strip(),
        category=payload.category,
        unit=payload.unit,
        calc_key=payload.calc_key,
        frequency=payload.frequency,
        owner_user_id=actor_user_id,
    )
    session.add(kpi)
    session.flush()
    session.add(
        BiKpiSnapshot(
            tenant_id=tenant_id,
            kpi_id=kpi.id,
            period_label=date.today().strftime("%Y-%m"),
            actual_value=ZERO,
            target_value=round_money(payload.target_value),
            status="initialized",
        )
    )
    session.refresh(kpi)
    session.commit()
    return kpi


def create_custom_report(
    session: Session, *, tenant_id: uuid.UUID, actor_user_id: uuid.UUID, payload: ReportCreate
) -> BiReportDefinition:
    if payload.dataset_key not in APPROVED_DATASETS:
        raise AppError(code="INVALID_DATASET", message="Unapproved dataset key.", status_code=400)
    rep = BiReportDefinition(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        dataset_key=payload.dataset_key,
        chart_type=payload.chart_type,
        dimensions=payload.dimensions,
        measures=payload.measures,
        filters_json=payload.filters_json,
        owner_user_id=actor_user_id,
    )
    session.add(rep)
    session.flush()
    session.refresh(rep)
    session.commit()
    return rep


def run_statistical_forecast(
    session: Session, *, tenant_id: uuid.UUID, metric_key: str, horizon: int = 3
) -> tuple[BiForecastRun, list[dict[str, str]]]:
    facts = session.execute(
        select(BiFactDailyFinancial.revenue_total, BiFactDailyFinancial.expense_total)
        .where(BiFactDailyFinancial.tenant_id == tenant_id)
        .order_by(BiFactDailyFinancial.fact_date.asc())
    ).all()
    series = [
        (Decimal(str(r[1])) if metric_key == "expenses" else Decimal(str(r[0]))) for r in facts
    ]
    preds, mae = forecast_moving_average(series, window=3, horizon=horizon)
    run = BiForecastRun(
        tenant_id=tenant_id,
        model_name="moving_average_3",
        metric_key=metric_key,
        mae=mae,
        confidence_label="estimated_statistical_forecast",
    )
    session.add(run)
    session.flush()
    for p in preds:
        session.add(
            BiForecastResult(
                tenant_id=tenant_id,
                run_id=run.id,
                period_index=int(p["period_index"]),
                predicted_value=Decimal(p["predicted"]),
                lower_bound=Decimal(p["lower_bound"]),
                upper_bound=Decimal(p["upper_bound"]),
            )
        )
    session.flush()
    session.refresh(run)
    session.commit()
    return run, preds


def ask_ai_insights(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    role: str,
    question: str,
) -> dict[str, Any]:
    """Validate NL question, enforce RBAC & RLS, summarize strictly authorized metrics."""
    parsed = parse_nl_analytics_intent(question)
    if not parsed.safe or parsed.dataset_key is None:
        _audit(
            session, tenant_id, actor_user_id, "ai.query_blocked", details={"reason": parsed.reason}
        )
        session.commit()
        raise AppError(
            code="AI_QUERY_BLOCKED",
            message=parsed.reason,
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    req_perm = APPROVED_DATASETS[parsed.dataset_key]["permission"]
    if not has_erp_permission(role, req_perm):
        raise AppError(
            code="PERMISSION_DENIED",
            message=f"Role '{role}' lacks '{req_perm}' to query '{parsed.dataset_key}'.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    metrics = get_domain_metrics(session, tenant_id, parsed.dataset_key)
    answer = DeterministicSummaryAdapter().summarize_metrics(question=question, metrics=metrics)
    _audit(session, tenant_id, actor_user_id, "ai.query_answered", parsed.dataset_key)
    session.commit()
    return {
        "dataset_key": parsed.dataset_key,
        "answer": answer,
        "metrics": metrics,
        "note": "AI insights are read-only and never execute financial actions.",
    }
