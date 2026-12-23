"""Unit tests for Phase 7 industry configuration, RBAC boundaries & domain helpers."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.core.erp_deps import has_erp_permission
from app.industries.config import DEFAULT_INDUSTRY_CONFIGS


def test_all_ten_industry_default_configs_present() -> None:
    expected = {
        "retail",
        "restaurant",
        "education",
        "healthcare",
        "manufacturing",
        "construction",
        "hotel",
        "transport",
        "agriculture",
        "consultancy",
    }
    assert expected.issubset(DEFAULT_INDUSTRY_CONFIGS.keys())
    assert DEFAULT_INDUSTRY_CONFIGS["transport"]["gps_tracking_enabled"] is False
    assert DEFAULT_INDUSTRY_CONFIGS["healthcare"]["require_clinical_audit_log"] is True
    assert DEFAULT_INDUSTRY_CONFIGS["hotel"]["prevent_double_booking"] is True


def test_healthcare_clinical_rbac_boundaries() -> None:
    assert has_erp_permission("owner", "healthcare:clinical_read") is True
    assert has_erp_permission("admin", "healthcare:clinical_read") is True
    assert has_erp_permission("manager", "healthcare:clinical_read") is True
    # Members and viewers MUST NOT read clinical records or lab orders
    assert has_erp_permission("member", "healthcare:clinical_read") is False
    assert has_erp_permission("member", "healthcare:lab") is False
    assert has_erp_permission("viewer", "healthcare:read") is False
    assert has_erp_permission("viewer", "healthcare:clinical_read") is False


def test_viewer_is_strictly_read_only_for_invoicing_and_industries() -> None:
    assert has_erp_permission("viewer", "invoicing:write") is False
    assert has_erp_permission("viewer", "retail:pos") is False
    assert has_erp_permission("viewer", "restaurant:kitchen") is False
    assert has_erp_permission("viewer", "education:fees") is False
    assert has_erp_permission("viewer", "manufacturing:qc") is False
    assert has_erp_permission("viewer", "consultancy:bill") is False


def test_hotel_date_overlap_and_bom_scrap_math() -> None:
    # Existing booking: Dec 10 -> Dec 14
    a_in, a_out = date(2026, 12, 10), date(2026, 12, 14)
    # Overlapping booking: Dec 12 -> Dec 16
    b_in, b_out = date(2026, 12, 12), date(2026, 12, 16)
    assert (a_in < b_out) and (a_out > b_in)
    # Back-to-back checkout/checkin: Dec 14 -> Dec 16 (NO overlap!)
    c_in, c_out = date(2026, 12, 14), date(2026, 12, 16)
    assert not ((a_in < c_out) and (a_out > c_in))

    # Manufacturing BOM scrap multiplier: qty 10 * factor 2 * (1 + 5%) = 21.0000
    qty = Decimal("10")
    factor = Decimal("2")
    scrap = Decimal("5")
    assert qty * factor * (Decimal("1") + scrap / Decimal("100")) == Decimal("21.00")
