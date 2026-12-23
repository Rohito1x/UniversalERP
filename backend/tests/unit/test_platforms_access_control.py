"""Unit tests for Industry Platform Catalog, Isolation Matrix & Access Control rules."""

from __future__ import annotations

import uuid

from app.platforms.catalog import (
    INDUSTRY_SLUG_TO_PLATFORM_CODE,
    PLATFORM_BY_CODE,
    PLATFORM_CATALOG,
    PROTECTED_INDUSTRY_ROUTES,
)
from app.platforms.schemas import PlatformChangeRequestCreate, PlatformCreateRequest


def test_all_20_required_platforms_seeded() -> None:
    expected = {
        "retail_erp",
        "wholesale_erp",
        "hotel_erp",
        "school_erp",
        "college_erp",
        "university_erp",
        "hospital_erp",
        "clinic_erp",
        "pharmacy_erp",
        "restaurant_erp",
        "cafe_erp",
        "manufacturing_erp",
        "construction_erp",
        "real_estate_erp",
        "transportation_erp",
        "logistics_erp",
        "agriculture_erp",
        "it_company_erp",
        "consultancy_erp",
        "general_business_erp",
    }
    actual = {p.platform_code for p in PLATFORM_CATALOG}
    assert actual == expected
    assert len(PLATFORM_CATALOG) == 20


def test_platform_codes_unique_and_routes_valid() -> None:
    seen: set[str] = set()
    for p in PLATFORM_CATALOG:
        assert p.platform_code not in seen
        seen.add(p.platform_code)
        assert p.dashboard_route.startswith("/")
        assert len(p.all_module_keys) >= 10
        assert "dashboard" in p.all_module_keys
        assert "accounting" in p.all_module_keys


def test_hotel_and_school_strictly_isolated() -> None:
    hotel_mods = set(PLATFORM_BY_CODE["hotel_erp"].all_module_keys)
    school_mods = set(PLATFORM_BY_CODE["school_erp"].all_module_keys)

    # Hotel gets hotel modules only
    assert {"room_management", "reservations", "guest_management", "housekeeping"}.issubset(
        hotel_mods
    )
    assert not hotel_mods.intersection(
        {"student_management", "examination", "patient_management", "work_orders"}
    )

    # School gets school modules only
    assert {"student_management", "teacher_management", "examination", "school_fees"}.issubset(
        school_mods
    )
    assert not school_mods.intersection(
        {"room_management", "housekeeping", "table_management", "patient_management", "work_orders"}
    )


def test_restaurant_hospital_manufacturing_isolation() -> None:
    rest = set(PLATFORM_BY_CODE["restaurant_erp"].all_module_keys)
    hosp = set(PLATFORM_BY_CODE["hospital_erp"].all_module_keys)
    mfg = set(PLATFORM_BY_CODE["manufacturing_erp"].all_module_keys)
    gen = set(PLATFORM_BY_CODE["general_business_erp"].all_module_keys)

    assert "kitchen_display" in rest and "patient_management" not in rest
    assert "patient_management" in hosp and "student_management" not in hosp
    assert "bill_of_materials" in mfg and "room_management" not in mfg
    assert not gen.intersection(
        {"room_management", "student_management", "patient_management", "kitchen_display"}
    )


def test_industry_slug_backfill_maps_to_valid_platforms() -> None:
    for slug, pcode in INDUSTRY_SLUG_TO_PLATFORM_CODE.items():
        assert slug
        assert pcode in PLATFORM_BY_CODE


def test_protected_routes_cover_all_industry_verticals() -> None:
    expected_prefixes = {
        "/retail",
        "/restaurant",
        "/education",
        "/healthcare",
        "/manufacturing",
        "/construction",
        "/hotel",
        "/transport",
        "/agriculture",
        "/consultancy",
    }
    assert set(PROTECTED_INDUSTRY_ROUTES.keys()) == expected_prefixes


def test_schema_validation_enforces_safe_inputs() -> None:
    req = PlatformCreateRequest(platform_code="solar_erp", platform_name="Solar ERP")
    assert req.is_active is True

    chg = PlatformChangeRequestCreate(
        target_platform_id=uuid.uuid4(),
        reason="Business expanded into hospitality operations",
        owner_confirmed=True,
    )
    assert chg.owner_confirmed is True
