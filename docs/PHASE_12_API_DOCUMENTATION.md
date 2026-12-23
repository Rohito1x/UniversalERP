# Phase 12 API Documentation

All routes under `/api/v1/bi/*` require JWT auth, active tenant RLS binding, and granular BI permissions (`bi:read`, `bi:executive`, `bi:finance`, `bi:sales`, `bi:hr`, `bi:inventory`, `bi:projects`, `bi:builder`, `bi:export`, `bi:forecast`, `bi:ai`, `bi:admin`):
- `GET /datasets` — returns only datasets allowed for caller role
- `GET /analytics/{dataset_key}` — controlled domain metrics from authoritative ERP tables
- `GET/POST /kpis` — KPI definitions (`ALLOWED_KPI_CALC_KEYS`, no SQL)
- `POST /etl/refresh`, `GET /etl/runs`, `GET /governance/lineage` — ETL pipeline & lineage
- `GET/POST /reports`, `POST /dashboards` — custom report/dashboard definitions
- `POST /forecast` — statistical moving-average forecast w/ MAE & `estimated_statistical_forecast` label
- `POST /alerts/rules`, `POST /fx-rates` — threshold alert rules & effective-dated FX rates
- `POST /ai/ask` — prompt-injection-guarded NL analytics over strictly authorized datasets
- `GET /exports/{dataset_key}/csv` — RBAC-protected CSV export
