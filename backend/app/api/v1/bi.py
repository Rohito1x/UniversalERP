"""Phase 12 BI, Executive Dashboard, Data Warehouse ETL, Forecasting & AI Insights APIs."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth, require_active_tenant_id
from app.bi import service as bi_svc
from app.bi.models import (
    BiBusinessAlertRule,
    BiDashboardDefinition,
    BiDataLineageRecord,
    BiDataPipelineRun,
    BiExchangeRateSnapshot,
    BiKpiDefinition,
    BiReportDefinition,
)
from app.core.erp_deps import has_erp_permission
from app.core.exceptions import AppError
from app.database.session import get_db
from app.reports.service import export_rows_csv
from app.tenants.service import resolve_authorized_tenant

router = APIRouter(prefix="/bi", tags=["Business Intelligence & Analytics"])


def _auth(db: Session, auth: AuthenticatedContext, perm: str) -> tuple[uuid.UUID, str]:
    tenant, membership = resolve_authorized_tenant(
        db, user_id=auth.user.id, tenant_id=require_active_tenant_id(auth)
    )
    if not has_erp_permission(membership.membership_role, perm):
        raise AppError(
            code="PERMISSION_DENIED",
            message=f"Role '{membership.membership_role}' lacks permission '{perm}'.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return tenant.id, membership.membership_role


@router.get("/datasets")
def list_datasets(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, str]]:
    _tid, role = _auth(db, auth, "bi:read")
    return [
        {"dataset_key": k, "domain": v["domain"], "required_permission": v["permission"]}
        for k, v in bi_svc.APPROVED_DATASETS.items()
        if has_erp_permission(role, v["permission"])
    ]


@router.get("/analytics/{dataset_key}")
def get_analytics(
    dataset_key: str,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    if dataset_key not in bi_svc.APPROVED_DATASETS:
        raise AppError(code="INVALID_DATASET", message="Unapproved dataset.", status_code=404)
    req_perm = bi_svc.APPROVED_DATASETS[dataset_key]["permission"]
    tid, _ = _auth(db, auth, req_perm)
    return bi_svc.get_domain_metrics(db, tid, dataset_key)


@router.get("/kpis")
def list_kpis(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "bi:read")
    rows = (
        db.execute(select(BiKpiDefinition).where(BiKpiDefinition.tenant_id == tid)).scalars().all()
    )
    return [
        {
            "id": str(k.id),
            "kpi_code": k.kpi_code,
            "name": k.name,
            "category": k.category,
            "calc_key": k.calc_key,
        }
        for k in rows
    ]


@router.post("/kpis", status_code=status.HTTP_201_CREATED)
def post_kpi(
    payload: bi_svc.KpiCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "bi:builder")
    k = bi_svc.create_kpi(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(k.id), "kpi_code": k.kpi_code}


@router.post("/etl/refresh", status_code=status.HTTP_201_CREATED)
def post_etl_refresh(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "bi:admin")
    run = bi_svc.run_bi_etl_pipeline(db, tenant_id=tid, actor_user_id=auth.user.id)
    return {"run_id": str(run.id), "status": run.status, "rows_processed": run.rows_processed}


@router.get("/etl/runs")
def list_etl_runs(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "bi:read")
    rows = (
        db.execute(
            select(BiDataPipelineRun)
            .where(BiDataPipelineRun.tenant_id == tid)
            .order_by(BiDataPipelineRun.started_at.desc())
            .limit(20)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": str(r.id),
            "pipeline_key": r.pipeline_key,
            "status": r.status,
            "rows_processed": r.rows_processed,
        }
        for r in rows
    ]


@router.get("/governance/lineage")
def list_lineage(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "bi:admin")
    rows = (
        db.execute(
            select(BiDataLineageRecord)
            .where(BiDataLineageRecord.tenant_id == tid)
            .order_by(BiDataLineageRecord.recorded_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    return [
        {"source_table": r.source_table, "target_table": r.target_table, "row_count": r.row_count}
        for r in rows
    ]


@router.get("/reports")
def list_reports(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    tid, _ = _auth(db, auth, "bi:read")
    rows = (
        db.execute(select(BiReportDefinition).where(BiReportDefinition.tenant_id == tid))
        .scalars()
        .all()
    )
    return [
        {"id": str(r.id), "name": r.name, "dataset_key": r.dataset_key, "chart_type": r.chart_type}
        for r in rows
    ]


@router.post("/reports", status_code=status.HTTP_201_CREATED)
def post_report(
    payload: bi_svc.ReportCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "bi:builder")
    r = bi_svc.create_custom_report(db, tenant_id=tid, actor_user_id=auth.user.id, payload=payload)
    return {"id": str(r.id), "name": r.name}


@router.post("/dashboards", status_code=status.HTTP_201_CREATED)
def post_dashboard(
    payload: bi_svc.DashboardCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "bi:builder")
    d = BiDashboardDefinition(
        tenant_id=tid,
        name=payload.name.strip(),
        scope=payload.scope,
        is_default=payload.is_default,
        owner_user_id=auth.user.id,
    )
    db.add(d)
    db.flush()
    db.refresh(d)
    db.commit()
    return {"id": str(d.id), "name": d.name, "scope": d.scope}


@router.post("/forecast")
def post_forecast(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    metric_key: str = Query(default="revenue"),
    horizon: int = Query(default=3, ge=1, le=12),
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "bi:forecast")
    run, preds = bi_svc.run_statistical_forecast(
        db, tenant_id=tid, metric_key=metric_key, horizon=horizon
    )
    return {
        "run_id": str(run.id),
        "model_name": run.model_name,
        "mae": str(run.mae),
        "confidence_label": run.confidence_label,
        "predictions": preds,
    }


@router.post("/alerts/rules", status_code=status.HTTP_201_CREATED)
def post_alert_rule(
    payload: bi_svc.AlertRuleCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, _ = _auth(db, auth, "bi:admin")
    r = BiBusinessAlertRule(tenant_id=tid, **payload.model_dump())
    db.add(r)
    db.flush()
    db.refresh(r)
    db.commit()
    return {"id": str(r.id), "name": r.name}


@router.post("/fx-rates", status_code=status.HTTP_201_CREATED)
def post_fx_rate(
    payload: bi_svc.FxRateCreate,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    from datetime import date

    tid, _ = _auth(db, auth, "bi:admin")
    fx = BiExchangeRateSnapshot(
        tenant_id=tid,
        from_currency=payload.from_currency.upper(),
        to_currency=payload.to_currency.upper(),
        rate=payload.rate,
        source=payload.source,
        effective_date=payload.effective_date or date.today(),
    )
    db.add(fx)
    db.flush()
    db.refresh(fx)
    db.commit()
    return {"id": str(fx.id), "pair": f"{fx.from_currency}/{fx.to_currency}", "rate": str(fx.rate)}


@router.post("/ai/ask")
def post_ai_ask(
    payload: bi_svc.AiAskIn,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    tid, role = _auth(db, auth, "bi:ai")
    return bi_svc.ask_ai_insights(
        db, tenant_id=tid, actor_user_id=auth.user.id, role=role, question=payload.question
    )


@router.get("/exports/{dataset_key}/csv")
def export_dataset_csv(
    dataset_key: str,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    if dataset_key not in bi_svc.APPROVED_DATASETS:
        raise AppError(code="INVALID_DATASET", message="Unapproved dataset.", status_code=404)
    tid, _ = _auth(db, auth, "bi:export")
    req_perm = bi_svc.APPROVED_DATASETS[dataset_key]["permission"]
    _auth(db, auth, req_perm)
    metrics = bi_svc.get_domain_metrics(db, tid, dataset_key)
    csv_data = export_rows_csv(["metric", "value"], [[k, str(v)] for k, v in metrics.items()])
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="bi_{dataset_key}.csv"'},
    )
