"""Unit tests for Phase 8 HR shifts/overnight attendance, leave math, payroll slabs & RBAC."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest

from app.core.erp_deps import has_erp_permission
from app.hr.service import compute_shift_attendance_metrics, count_leave_days
from app.payroll.models import PayrollTaxRule
from app.payroll.service import calculate_progressive_tax, compute_monthly_payroll_breakdown


def test_overnight_shift_attendance_and_overtime() -> None:
    # Night shift 22:00 -> 06:00 (10h gross - 1h break = 9h worked => 1h OT)
    worked, ot, late, early, status = compute_shift_attendance_metrics(
        attendance_date=date(2026, 12, 20),
        check_in_at=datetime(2026, 12, 20, 22, 10, tzinfo=UTC),  # within 15m grace
        check_out_at=datetime(2026, 12, 21, 8, 10, tzinfo=UTC),
        shift_start=time(22, 0),
        shift_end=time(6, 0),
        is_overnight=True,
        grace_minutes=15,
        break_minutes=60,
        standard_hours=Decimal("8.00"),
    )
    assert worked == Decimal("9.00")
    assert ot == Decimal("1.00")
    assert late == 0
    assert early == 0
    assert status == "present"


def test_late_arrival_beyond_grace() -> None:
    _worked, _ot, late, _early, status = compute_shift_attendance_metrics(
        attendance_date=date(2026, 12, 20),
        check_in_at=datetime(2026, 12, 20, 9, 30, tzinfo=UTC),
        check_out_at=datetime(2026, 12, 20, 18, 0, tzinfo=UTC),
        shift_start=time(9, 0),
        shift_end=time(17, 0),
        is_overnight=False,
        grace_minutes=15,
        break_minutes=60,
    )
    assert late == 30
    assert status == "late"


def test_leave_day_count_validation() -> None:
    assert count_leave_days(date(2026, 12, 1), date(2026, 12, 3)) == Decimal("3.00")
    with pytest.raises(ValueError, match="end_date"):
        count_leave_days(date(2026, 12, 5), date(2026, 12, 1))


def test_progressive_nepal_style_tax_slabs() -> None:
    slabs = [
        {"up_to": "500000", "rate_percent": "1"},
        {"up_to": "700000", "rate_percent": "10"},
        {"up_to": "1000000", "rate_percent": "20"},
        {"up_to": None, "rate_percent": "30"},
    ]
    # Income = 800,000:
    # 500,000 * 1%  =  5,000
    # 200,000 * 10% = 20,000
    # 100,000 * 20% = 20,000
    # Total         = 45,000.0000
    assert calculate_progressive_tax(Decimal("800000"), slabs) == Decimal("45000.0000")


def test_monthly_payroll_breakdown_decimal_exact() -> None:
    rule = PayrollTaxRule(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        country_iso="NP",
        fiscal_year="2083/84",
        filing_status="single",
        effective_from=date(2026, 7, 17),
        slabs=[
            {"up_to": "500000", "rate_percent": "1"},
            {"up_to": "700000", "rate_percent": "10"},
            {"up_to": None, "rate_percent": "20"},
        ],
        pf_employee_percent=Decimal("10.000"),
        pf_employer_percent=Decimal("10.000"),
        ssf_employee_percent=Decimal("0.000"),
        ssf_employer_percent=Decimal("0.000"),
    )
    res = compute_monthly_payroll_breakdown(
        basic_salary=Decimal("50000"),
        extra_earnings=Decimal("10000"),
        tax_rule=rule,
        loan_deduction=Decimal("2000"),
    )
    assert res["gross_earnings"] == Decimal("60000.0000")
    assert res["pf_employee"] == Decimal("5000.0000")
    assert res["pf_employer"] == Decimal("5000.0000")
    # Annual taxable = (60,000 - 5,000) * 12 = 660,000
    # Tax = 500,000*1% (5,000) + 160,000*10% (16,000) = 21,000 / 12 = 1,750.0000
    assert res["tax_deduction"] == Decimal("1750.0000")
    assert res["total_deductions"] == Decimal("8750.0000")
    assert res["net_salary"] == Decimal("51250.0000")


def test_hr_and_payroll_rbac_boundaries() -> None:
    assert has_erp_permission("member", "hr:self") is True
    assert has_erp_permission("member", "payroll:process") is False
    assert has_erp_permission("member", "hr:documents") is False
    assert has_erp_permission("member", "hr:leave_approve") is False
    assert has_erp_permission("viewer", "hr:self") is False
    assert has_erp_permission("manager", "payroll:approve") is True
    assert has_erp_permission("manager", "hr:reports_export") is True
