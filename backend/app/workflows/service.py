"""Phase 10F reusable declarative business approval workflow engine (zero arbitrary code)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.workflows.models import (
    WfApprovalRecord,
    WfDefinition,
    WfExecution,
    WfStage,
    WfVersion,
)


class StageSpec(BaseModel):
    stage_order: int = Field(..., ge=1)
    name: str = Field(..., min_length=2, max_length=120)
    approval_mode: str = Field(default="sequential", pattern="^(sequential|parallel)$")
    approver_role: str | None = None
    approver_user_id: uuid.UUID | None = None
    escalation_hours: int = Field(default=48, ge=1)


class WorkflowDefCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=160)
    entity_type: str = Field(..., min_length=2, max_length=64)
    trigger_conditions: dict[str, Any] = Field(default_factory=dict)
    stages: list[StageSpec] = Field(..., min_length=1)


class WorkflowStartIn(BaseModel):
    definition_id: uuid.UUID
    entity_type: str
    entity_id: str
    idempotency_key: str = Field(..., min_length=3, max_length=160)


class WorkflowDecisionIn(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected|delegated|resubmitted)$")
    delegated_to_user_id: uuid.UUID | None = None
    comments: str | None = None


def create_workflow_definition(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: WorkflowDefCreate,
) -> tuple[WfDefinition, WfVersion]:
    defn = WfDefinition(
        tenant_id=tenant_id,
        code=payload.code.strip().lower(),
        name=payload.name.strip(),
        entity_type=payload.entity_type.strip().lower(),
        created_by=actor_user_id,
    )
    session.add(defn)
    session.flush()
    ver = WfVersion(
        tenant_id=tenant_id,
        definition_id=defn.id,
        version_number=1,
        trigger_conditions=payload.trigger_conditions,
        is_published=True,
    )
    session.add(ver)
    session.flush()
    for st in sorted(payload.stages, key=lambda s: s.stage_order):
        session.add(
            WfStage(
                tenant_id=tenant_id,
                version_id=ver.id,
                stage_order=st.stage_order,
                name=st.name,
                approval_mode=st.approval_mode,
                approver_role=st.approver_role,
                approver_user_id=st.approver_user_id,
                escalation_hours=st.escalation_hours,
            )
        )
    session.flush()
    session.refresh(defn)
    session.refresh(ver)
    session.commit()
    return defn, ver


def start_workflow_execution(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    payload: WorkflowStartIn,
) -> tuple[WfExecution, bool]:
    """Start an idempotent workflow execution (returns existing execution if key repeated)."""
    existing = session.execute(
        select(WfExecution).where(
            WfExecution.tenant_id == tenant_id,
            WfExecution.idempotency_key == payload.idempotency_key,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing, True
    ver = session.execute(
        select(WfVersion)
        .where(
            WfVersion.tenant_id == tenant_id,
            WfVersion.definition_id == payload.definition_id,
            WfVersion.is_published.is_(True),
        )
        .order_by(WfVersion.version_number.desc())
        .limit(1)
    ).scalar_one_or_none()
    if ver is None:
        raise AppError(
            code="WORKFLOW_VERSION_NOT_FOUND",
            message="Published workflow version missing.",
            status_code=404,
        )
    first_stage = session.execute(
        select(WfStage)
        .where(WfStage.tenant_id == tenant_id, WfStage.version_id == ver.id)
        .order_by(WfStage.stage_order.asc())
        .limit(1)
    ).scalar_one_or_none()
    if first_stage is None:
        raise AppError(code="WORKFLOW_EMPTY", message="Workflow has no stages.", status_code=400)
    ex = WfExecution(
        tenant_id=tenant_id,
        definition_id=payload.definition_id,
        version_id=ver.id,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        idempotency_key=payload.idempotency_key,
        current_stage_order=first_stage.stage_order,
        status="in_progress",
        initiated_by=actor_user_id,
    )
    session.add(ex)
    session.flush()
    session.refresh(ex)
    session.commit()
    return ex, False


def decide_workflow_step(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    execution_id: uuid.UUID,
    payload: WorkflowDecisionIn,
) -> WfExecution:
    ex = session.get(WfExecution, execution_id)
    if ex is None or ex.tenant_id != tenant_id:
        raise AppError(
            code="EXECUTION_NOT_FOUND", message="Workflow execution not found.", status_code=404
        )
    if ex.status in ("approved", "cancelled"):
        raise AppError(
            code="WORKFLOW_ALREADY_FINAL",
            message="Workflow already completed.",
            status_code=status.HTTP_409_CONFLICT,
        )
    session.add(
        WfApprovalRecord(
            tenant_id=tenant_id,
            execution_id=ex.id,
            stage_order=ex.current_stage_order,
            actor_user_id=actor_user_id,
            delegated_to_user_id=payload.delegated_to_user_id,
            decision=payload.decision,
            comments=payload.comments,
        )
    )
    if payload.decision == "rejected":
        ex.status = "rejected"
        ex.completed_at = datetime.now(tz=UTC)
    elif payload.decision == "resubmitted":
        ex.status = "in_progress"
        ex.current_stage_order = 1
        ex.completed_at = None
    elif payload.decision == "approved":
        next_stage = session.execute(
            select(WfStage)
            .where(
                WfStage.tenant_id == tenant_id,
                WfStage.version_id == ex.version_id,
                WfStage.stage_order > ex.current_stage_order,
            )
            .order_by(WfStage.stage_order.asc())
            .limit(1)
        ).scalar_one_or_none()
        if next_stage is not None:
            ex.current_stage_order = next_stage.stage_order
            ex.status = "in_progress"
        else:
            ex.status = "approved"
            ex.completed_at = datetime.now(tz=UTC)
    session.flush()
    session.refresh(ex)
    session.commit()
    return ex
