# Phase 12 AI Security, Forecasting & Deployment Guide

## AI Security Controls
- Zero raw SQL generation and zero LLM access to database credentials or connection strings.
- All natural-language questions pass `parse_nl_analytics_intent()` which blocks SQL keywords/comments and secret/prompt-injection attempts (`AI_QUERY_BLOCKED`, HTTP `400`).
- Every AI request is checked against caller RBAC (`APPROVED_DATASETS[key]["permission"]`), executed inside PostgreSQL transaction-local `FORCE RLS`, and logged in append-only `bi_analytics_audit_logs`.
- AI insights are strictly read-only and never initiate payments, payroll, purchases, or accounting entries.

## Forecasting Disclaimer
- Uses transparent moving-average statistical forecasting with holdout MAE (`confidence_label = "estimated_statistical_forecast"`).
- Forecasts are never guaranteed demand outcomes and never automatically execute financial transactions.

## Deployment
1. `alembic upgrade head` (`0012_bi_warehouse_analytics_ai`)
2. `docker compose build backend frontend; docker compose up -d`
3. Verify `GET /api/v1/health/ready` and `http://127.0.0.1:3000/bi`.
