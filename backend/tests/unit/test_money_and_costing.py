"""Unit tests for decimal-safe monetary calculations, tax modes, WAC costing & date presets."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.core.money import calculate_line, compute_weighted_average_cost, to_decimal
from app.dashboard.service import resolve_date_range


def test_decimal_tax_exclusive_and_inclusive() -> None:
    excl = calculate_line(
        quantity=Decimal("2"),
        unit_price=Decimal("100.00"),
        discount_amount=Decimal("20.00"),
        tax_rate=Decimal("13"),
        tax_inclusive=False,
    )
    assert excl.gross_amount == Decimal("200.0000")
    assert excl.taxable_amount == Decimal("180.0000")
    assert excl.tax_amount == Decimal("23.4000")
    assert excl.line_total == Decimal("203.4000")

    incl = calculate_line(
        quantity=Decimal("1"),
        unit_price=Decimal("113.00"),
        tax_rate=Decimal("13"),
        tax_inclusive=True,
    )
    assert incl.taxable_amount == Decimal("100.0000")
    assert incl.tax_amount == Decimal("13.0000")
    assert incl.line_total == Decimal("113.0000")


def test_float_money_and_invalid_discount_rejected() -> None:
    with pytest.raises(ValueError, match="Floating-point"):
        to_decimal(12.34)  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="exceed gross"):
        calculate_line(
            quantity=Decimal("1"),
            unit_price=Decimal("50"),
            discount_amount=Decimal("60"),
        )


def test_weighted_average_cost_computation() -> None:
    # 10 @ 100 + 10 @ 200 -> 150
    wac = compute_weighted_average_cost(
        existing_qty=Decimal("10"),
        existing_avg_cost=Decimal("100"),
        incoming_qty=Decimal("10"),
        incoming_unit_cost=Decimal("200"),
    )
    assert wac == Decimal("150.0000")

    # Negative base floored to 0 before averaging
    wac_neg = compute_weighted_average_cost(
        existing_qty=Decimal("-2"),
        existing_avg_cost=Decimal("50"),
        incoming_qty=Decimal("5"),
        incoming_unit_cost=Decimal("120"),
    )
    assert wac_neg == Decimal("120.0000")


def test_dashboard_date_presets() -> None:
    today = date.today()
    s, e = resolve_date_range("today", None, None)
    assert s == today and e == today
    s7, e7 = resolve_date_range("last_7_days", None, None)
    assert (e7 - s7).days == 6
    sc, ec = resolve_date_range("custom", date(2026, 1, 1), date(2026, 1, 31))
    assert sc == date(2026, 1, 1) and ec == date(2026, 1, 31)
