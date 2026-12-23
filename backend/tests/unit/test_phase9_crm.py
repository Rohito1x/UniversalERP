"""Unit tests for Phase 9 CRM scoring, weighted pipeline, SLA math, automation & RBAC."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from app.core.erp_deps import has_erp_permission
from app.crm.adapters import UnconfiguredCaptchaVerifier, UnconfiguredEmailAdapter
from app.crm.automation_service import ALLOWED_ACTIONS, ALLOWED_TRIGGERS, conditions_match
from app.crm.engagement_models import CrmLeadScoringRule
from app.crm.engagement_service import (
    calculate_lead_score,
    calculate_weighted_pipeline_value,
    normalize_contact_phone,
)
from app.crm.marketing_service import compute_campaign_roi
from app.crm.support_service import calculate_sla_deadline


def test_normalize_nepal_and_international_phone() -> None:
    assert normalize_contact_phone("9841234567") == "9779841234567"
    assert normalize_contact_phone("+977-984-1234567") == "9779841234567"
    assert normalize_contact_phone("001-415-555-0199") == "14155550199"
    assert normalize_contact_phone("   ") is None


def test_lead_scoring_rules_declarative() -> None:
    rules = [
        CrmLeadScoringRule(
            id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            name="High Budget",
            field_name="estimated_budget",
            operator="gte",
            expected_value="100000",
            points=40,
            is_active=True,
        ),
        CrmLeadScoringRule(
            id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            name="Tech Industry",
            field_name="industry",
            operator="contains",
            expected_value="software",
            points=25,
            is_active=True,
        ),
        CrmLeadScoringRule(
            id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            name="Inactive Bonus",
            field_name="industry",
            operator="contains",
            expected_value="software",
            points=50,
            is_active=False,
        ),
    ]
    score, matched = calculate_lead_score(
        {"estimated_budget": Decimal("250000"), "industry": "Enterprise Software"}, rules
    )
    assert score == 65
    assert matched == ["High Budget", "Tech Industry"]


def test_weighted_pipeline_decimal_exact() -> None:
    assert calculate_weighted_pipeline_value(Decimal("125000.00"), Decimal("65.00")) == Decimal(
        "81250.0000"
    )
    assert calculate_weighted_pipeline_value(Decimal("100000"), Decimal("0")) == Decimal("0.0000")


def test_campaign_roi_calculation() -> None:
    assert compute_campaign_roi(Decimal("150000"), Decimal("50000")) == Decimal("200.0000")
    assert compute_campaign_roi(Decimal("10000"), Decimal("0")) == Decimal("0.0000")


def test_sla_deadline_skips_nepal_saturday_weekend() -> None:
    # Friday 2026-12-18 17:00 Asia/Kathmandu (UTC+05:45 = 11:15 UTC)
    # Business hours 09:00-18:00, Saturday (weekday 5) closed -> 120 mins lands Sunday 10:00 NPT
    start_utc = datetime(2026, 12, 18, 11, 15, tzinfo=UTC)
    due_utc = calculate_sla_deadline(
        start_utc,
        120,
        tz_name="Asia/Kathmandu",
        business_hours_only=True,
        work_start="09:00",
        work_end="18:00",
        weekend_days={5},
    )
    # Sunday 2026-12-20 10:00 NPT = 04:15 UTC
    assert due_utc == datetime(2026, 12, 20, 4, 15, tzinfo=UTC)


def test_automation_condition_allowlist_and_adapters() -> None:
    assert "lead.created" in ALLOWED_TRIGGERS
    assert "create_task" in ALLOWED_ACTIONS
    assert (
        conditions_match(
            {"priority": ["high", "urgent"], "source_name": "Website"},
            {"priority": "high", "source_name": "Website"},
        )
        is True
    )
    assert conditions_match({"priority": "low"}, {"priority": "high"}) is False
    # Unconfigured providers must NEVER fabricate delivery or captcha pass
    assert (
        UnconfiguredEmailAdapter()
        .send_email(recipient="a@b.com", subject="s", body_html="h", body_text="t")
        .status
        == "provider_unconfigured"
    )
    assert UnconfiguredCaptchaVerifier().verify_token("any-token") is False


def test_crm_rbac_boundaries() -> None:
    assert has_erp_permission("manager", "crm:campaigns_send") is True
    assert has_erp_permission("manager", "crm:automation_manage") is True
    assert has_erp_permission("member", "crm:write") is True
    assert has_erp_permission("member", "crm:campaigns_send") is False
    assert has_erp_permission("member", "crm:automation_manage") is False
    assert has_erp_permission("member", "crm:reports_export") is False
    assert has_erp_permission("viewer", "crm:read") is True
    assert has_erp_permission("viewer", "crm:write") is False
    assert has_erp_permission("viewer", "support_portal:access") is False
