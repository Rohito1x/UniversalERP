"""Unit tests for Phase 10 DAG cycle prevention, progress, budgets, resources & RBAC."""

from __future__ import annotations

import uuid
from decimal import Decimal

from app.core.erp_deps import has_erp_permission
from app.dms.signature_adapter import UnconfiguredESignatureAdapter
from app.projects.models import PmProjectTask
from app.projects.service import (
    compute_budget_summary,
    compute_project_progress,
    detect_resource_overallocation,
    would_create_dependency_cycle,
)


def test_task_dependency_cycle_detection() -> None:
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    edges = [(a, b), (b, c)]
    assert would_create_dependency_cycle(edges, a, a) is True
    assert would_create_dependency_cycle(edges, c, a) is True
    assert would_create_dependency_cycle(edges, a, c) is False


def test_project_progress_excludes_cancelled_tasks() -> None:
    tid, pid = uuid.uuid4(), uuid.uuid4()
    tasks = [
        PmProjectTask(
            id=uuid.uuid4(),
            tenant_id=tid,
            project_id=pid,
            task_code="T1",
            title="1",
            status="completed",
            completion_percent=Decimal("100"),
        ),
        PmProjectTask(
            id=uuid.uuid4(),
            tenant_id=tid,
            project_id=pid,
            task_code="T2",
            title="2",
            status="in_progress",
            completion_percent=Decimal("50"),
        ),
        PmProjectTask(
            id=uuid.uuid4(),
            tenant_id=tid,
            project_id=pid,
            task_code="T3",
            title="3",
            status="cancelled",
            completion_percent=Decimal("0"),
        ),
    ]
    assert compute_project_progress(tasks) == Decimal("75.00")


def test_budget_summary_and_resource_overallocation() -> None:
    summary = compute_budget_summary(Decimal("200000"), Decimal("50000"))
    assert summary["variance"] == "150000.0000"
    assert summary["utilization_percent"] == "25.0000"
    assert detect_resource_overallocation([Decimal("60"), Decimal("30")], Decimal("20")) is True
    assert detect_resource_overallocation([Decimal("60")], Decimal("40")) is False


def test_unconfigured_esignature_adapter_honest_status() -> None:
    res = UnconfiguredESignatureAdapter().request_signature(
        document_sha256="abc123", signer_email="signer@example.com", title="NDA"
    )
    assert res.status == "provider_unconfigured"


def test_phase10_rbac_boundaries() -> None:
    assert has_erp_permission("manager", "pm:budget_write") is True
    assert has_erp_permission("manager", "dms:approve") is True
    assert has_erp_permission("manager", "wf:approve") is True
    assert has_erp_permission("member", "pm:time_entry") is True
    assert has_erp_permission("member", "pm:budget_write") is False
    assert has_erp_permission("member", "dms:approve") is False
    assert has_erp_permission("member", "wf:manage") is False
    assert has_erp_permission("viewer", "pm:read") is True
    assert has_erp_permission("viewer", "pm:write") is False
    assert has_erp_permission("viewer", "dms:write") is False
