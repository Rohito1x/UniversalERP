"""Unit tests for Phase 11 landed costs, 3-way matching, replenishment, forecasting & RBAC."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.core.erp_deps import has_erp_permission
from app.scm.adapters import UnconfiguredLogisticsAdapter
from app.scm.service import (
    allocate_landed_costs,
    compute_replenishment_qty,
    compute_stockout_forecast,
    evaluate_three_way_match,
)


def test_landed_cost_allocation_exact_sum() -> None:
    allocs = allocate_landed_costs(Decimal("100.00"), [Decimal("1"), Decimal("1"), Decimal("1")])
    assert sum(allocs, Decimal("0")) == Decimal("100.0000")
    assert allocs[-1] == Decimal("33.3334")


def test_three_way_match_statuses() -> None:
    assert (
        evaluate_three_way_match(
            po_total=Decimal("1000"), grn_total=None, invoice_total=Decimal("1000")
        )[0]
        == "missing_receipt"
    )
    assert (
        evaluate_three_way_match(
            po_total=Decimal("1000"), grn_total=Decimal("1000"), invoice_total=None
        )[0]
        == "missing_invoice"
    )
    assert evaluate_three_way_match(
        po_total=Decimal("1000"), grn_total=Decimal("1000"), invoice_total=Decimal("1000")
    ) == ("exact_match", Decimal("0.0000"))
    assert (
        evaluate_three_way_match(
            po_total=Decimal("1000"), grn_total=Decimal("800"), invoice_total=Decimal("1000")
        )[0]
        == "quantity_variance"
    )
    assert evaluate_three_way_match(
        po_total=Decimal("1000"), grn_total=Decimal("1000"), invoice_total=Decimal("1150")
    ) == ("price_variance", Decimal("150.0000"))


def test_replenishment_and_forecasting() -> None:
    assert compute_replenishment_qty(
        on_hand=Decimal("10"),
        reserved=Decimal("2"),
        incoming=Decimal("0"),
        reorder_point=Decimal("10"),
        safety_stock=Decimal("5"),
        max_stock=Decimal("50"),
        default_reorder_qty=Decimal("25"),
    ) == Decimal("42.0000")
    stockout, conf = compute_stockout_forecast(
        on_hand=Decimal("30"), avg_daily_consumption=Decimal("3"), as_of=date(2026, 12, 1)
    )
    assert stockout == date(2026, 12, 11)
    assert conf == "statistical_moving_average"
    assert (
        UnconfiguredLogisticsAdapter().get_tracking_status(shipment_number="SHP-1").status
        == "provider_unconfigured"
    )


def test_scm_rbac_banking_and_approvals() -> None:
    assert has_erp_permission("manager", "scm:banking_read") is True
    assert has_erp_permission("manager", "scm:match") is True
    assert has_erp_permission("member", "scm:warehouse") is True
    assert has_erp_permission("member", "scm:banking_read") is False
    assert has_erp_permission("member", "scm:approve") is False
    assert has_erp_permission("viewer", "scm:read") is True
    assert has_erp_permission("viewer", "scm:write") is False
    assert has_erp_permission("viewer", "supplier_portal:access") is False
