"""Phase 9F declarative CRM automation engine and CRM analytics/reports.

Strict security guardrails:
- NO eval(), exec(), or arbitrary code execution.
- Explicit trigger and action allowlists.
- Idempotency keys prevent duplicate execution.
- Depth cap prevents infinite trigger loops.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.core.money import ZERO, round_money
from app.crm.engagement_models import (
    CrmAuditLog,
    CrmAutomationExecution,
    CrmAutomationRule,
    CrmCustomerFeedback,
    CrmLead,
    CrmMarketingCampaign,
    CrmOpportunity,
    CrmSupportTicket,
    CrmTask,
)
from app.hr.models import InAppNotification

ALLOWED_TRIGGERS = frozenset(
    {
        "lead.created",
        "lead.assigned",
        "lead.status_changed",
        "opportunity.stage_changed",
        "followup.overdue",
        "quotation.accepted",
        "ticket.created",
        "ticket.sla_breached",
        "customer.inactive",
    }
)

ALLOWED_ACTIONS = frozenset(
    {
        "create_task",
        "send_notification",
        "log_reminder",
    }
)

MAX_AUTOMATION_DEPTH = 2


class AutomationRuleCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    trigger_event: str
    conditions: dict[str, Any] = Field(default_factory=dict)
    action_type: str
    action_config: dict[str, Any] = Field(default_factory=dict)
    max_retries: int = Field(default=2, ge=0, le=5)
    is_enabled: bool = True


def record_crm_audit(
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
        CrmAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
        )
    )


def conditions_match(conditions: dict[str, Any], event_data: dict[str, Any]) -> bool:
    """Safe declarative equality/membership condition matcher (no code execution)."""
    for key, expected in conditions.items():
        actual = event_data.get(key)
        if isinstance(expected, list):
            if actual not in expected:
                return False
        elif str(actual) != str(expected):
            return False
    return True


def create_automation_rule(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: AutomationRuleCreate,
) -> CrmAutomationRule:
    if payload.trigger_event not in ALLOWED_TRIGGERS:
        raise AppError(
            code="INVALID_TRIGGER",
            message=f"Unsupported trigger '{payload.trigger_event}'.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if payload.action_type not in ALLOWED_ACTIONS:
        raise AppError(
            code="INVALID_ACTION",
            message=f"Unsupported action '{payload.action_type}'.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    rule = CrmAutomationRule(
        tenant_id=tenant_id,
        name=payload.name.strip(),
        trigger_event=payload.trigger_event,
        conditions=payload.conditions,
        action_type=payload.action_type,
        action_config=payload.action_config,
        max_retries=payload.max_retries,
        is_enabled=payload.is_enabled,
        created_by=actor_user_id,
    )
    session.add(rule)
    session.flush()
    record_crm_audit(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="automation_rule.created",
        resource_type="automation_rule",
        resource_id=str(rule.id),
        details={"trigger": rule.trigger_event, "action": rule.action_type},
    )
    session.refresh(rule)
    session.commit()
    return rule


def emit_automation_event(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    trigger_event: str,
    event_data: dict[str, Any],
    idempotency_key: str,
    depth: int = 0,
) -> list[dict[str, Any]]:
    """Run matching enabled rules idempotently inside the current RLS transaction."""
    if depth >= MAX_AUTOMATION_DEPTH or trigger_event not in ALLOWED_TRIGGERS:
        return []

    rules = (
        session.execute(
            select(CrmAutomationRule).where(
                CrmAutomationRule.tenant_id == tenant_id,
                CrmAutomationRule.trigger_event == trigger_event,
                CrmAutomationRule.is_enabled.is_(True),
            )
        )
        .scalars()
        .all()
    )
    results: list[dict[str, Any]] = []
    for rule in rules:
        if not conditions_match(rule.conditions or {}, event_data):
            continue
        existing = session.execute(
            select(CrmAutomationExecution.id).where(
                CrmAutomationExecution.tenant_id == tenant_id,
                CrmAutomationExecution.rule_id == rule.id,
                CrmAutomationExecution.idempotency_key == idempotency_key,
            )
        ).first()
        if existing is not None:
            results.append({"rule_id": str(rule.id), "status": "skipped_duplicate"})
            continue

        exec_status = "succeeded"
        details: dict[str, Any] = {}
        try:
            cfg = rule.action_config or {}
            recipient_raw = cfg.get("recipient_user_id") or event_data.get("owner_user_id")
            if rule.action_type == "create_task":
                due_hours = int(cfg.get("due_in_hours", 24))
                task = CrmTask(
                    tenant_id=tenant_id,
                    title=str(cfg.get("title", f"Follow up: {trigger_event}"))[:200],
                    description=str(cfg.get("description", "")),
                    due_at=datetime.now(tz=UTC) + timedelta(hours=max(1, due_hours)),
                    priority=str(cfg.get("priority", "medium")),
                    assigned_user_id=uuid.UUID(str(recipient_raw)) if recipient_raw else None,
                    lead_id=uuid.UUID(str(event_data["lead_id"]))
                    if event_data.get("lead_id")
                    else None,
                    opportunity_id=uuid.UUID(str(event_data["opportunity_id"]))
                    if event_data.get("opportunity_id")
                    else None,
                )
                session.add(task)
                session.flush()
                details = {"task_id": str(task.id)}
            elif rule.action_type in ("send_notification", "log_reminder") and recipient_raw:
                notif = InAppNotification(
                    tenant_id=tenant_id,
                    recipient_user_id=uuid.UUID(str(recipient_raw)),
                    event_type=f"crm.{trigger_event}",
                    title=str(cfg.get("title", f"CRM Alert: {trigger_event}"))[:180],
                    message=str(cfg.get("message", f"Automated alert for {trigger_event}.")),
                )
                session.add(notif)
                session.flush()
                details = {"notification_id": str(notif.id)}
        except (ValueError, KeyError, TypeError) as exc:
            exec_status = "failed"
            details = {"error": str(exc)[:240]}

        session.add(
            CrmAutomationExecution(
                tenant_id=tenant_id,
                rule_id=rule.id,
                idempotency_key=idempotency_key,
                trigger_event=trigger_event,
                status=exec_status,
                attempts=1,
                result_details=details,
            )
        )
        results.append({"rule_id": str(rule.id), "status": exec_status, **details})
    session.flush()
    return results


def build_crm_reports(session: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    source_rows = session.execute(
        select(CrmLead.source_name, func.count(CrmLead.id))
        .where(CrmLead.tenant_id == tenant_id)
        .group_by(CrmLead.source_name)
    ).all()
    total_leads = sum(r[1] for r in source_rows)
    converted_leads = (
        session.scalar(
            select(func.count(CrmLead.id)).where(
                CrmLead.tenant_id == tenant_id, CrmLead.status == "converted"
            )
        )
        or 0
    )
    opp_rows = session.execute(
        select(
            CrmOpportunity.status,
            func.count(CrmOpportunity.id),
            func.coalesce(func.sum(CrmOpportunity.value), 0),
            func.coalesce(func.sum(CrmOpportunity.weighted_value), 0),
        )
        .where(CrmOpportunity.tenant_id == tenant_id)
        .group_by(CrmOpportunity.status)
    ).all()
    camp_rows = session.execute(
        select(
            func.coalesce(func.sum(CrmMarketingCampaign.budget), 0),
            func.coalesce(func.sum(CrmMarketingCampaign.actual_spend), 0),
        ).where(CrmMarketingCampaign.tenant_id == tenant_id)
    ).one()
    total_tickets = (
        session.scalar(
            select(func.count(CrmSupportTicket.id)).where(CrmSupportTicket.tenant_id == tenant_id)
        )
        or 0
    )
    breached_tickets = (
        session.scalar(
            select(func.count(CrmSupportTicket.id)).where(
                CrmSupportTicket.tenant_id == tenant_id,
                CrmSupportTicket.sla_breached.is_(True),
            )
        )
        or 0
    )
    avg_csat = session.scalar(
        select(func.avg(CrmCustomerFeedback.rating)).where(
            CrmCustomerFeedback.tenant_id == tenant_id
        )
    )
    conv_rate = (
        round_money((Decimal(converted_leads) * Decimal("100")) / Decimal(total_leads))
        if total_leads
        else ZERO
    )
    return {
        "lead_sources": [
            {"source": r[0] or "Unspecified", "count": int(r[1])} for r in source_rows
        ],
        "total_leads": int(total_leads),
        "converted_leads": int(converted_leads),
        "conversion_rate_percent": str(conv_rate),
        "opportunities_by_status": [
            {
                "status": r[0],
                "count": int(r[1]),
                "total_value": str(round_money(Decimal(str(r[2])))),
                "weighted_value": str(round_money(Decimal(str(r[3])))),
            }
            for r in opp_rows
        ],
        "marketing_budget": str(round_money(Decimal(str(camp_rows[0])))),
        "marketing_spend": str(round_money(Decimal(str(camp_rows[1])))),
        "total_tickets": int(total_tickets),
        "sla_breached_tickets": int(breached_tickets),
        "avg_csat": str(round_money(Decimal(str(avg_csat)))) if avg_csat is not None else "0.0000",
    }
