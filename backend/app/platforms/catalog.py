"""Declarative seed catalog for the 20 Industry ERP Platforms.

Single source of truth reused by migration 0014 and unit tests.
Every platform maps strictly to:
- its Phase 3 ``industries.slug`` (if applicable)
- its dedicated frontend dashboard route
- exact ``module_registry.module_key`` entries (industry-specific + shared)
- allowed frontend route prefixes for client-side route guards
- dashboard KPI widget descriptors, terminology, and workflow metadata
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Universal baseline modules shared across every platform (always subject to tenant status & RBAC)
CORE_SHARED_MODULES: tuple[str, ...] = (
    "dashboard",
    "business_profile",
    "accounting",
    "invoicing",
    "tax_config",
    "expenses",
    "reports",
    "notifications",
    "settings",
    "employees",
    "payroll",
)

# Trade / commerce shared modules enabled only on platforms that sell/buy physical goods or services
COMMERCE_SHARED_MODULES: tuple[str, ...] = (
    "customers",
    "suppliers",
    "sales",
    "purchases",
    "products",
    "inventory",
    "crm",
)

# Map existing Phase 3 industry slugs -> default primary platform_code for backfill & onboarding
INDUSTRY_SLUG_TO_PLATFORM_CODE: dict[str, str] = {
    "retail_wholesale": "retail_erp",
    "hotel_hospitality": "hotel_erp",
    "education_school": "school_erp",
    "healthcare_clinic": "hospital_erp",
    "restaurant_cafe": "restaurant_erp",
    "manufacturing": "manufacturing_erp",
    "construction": "construction_erp",
    "transportation_logistics": "transportation_erp",
    "agriculture": "agriculture_erp",
    "it_consultancy": "it_company_erp",
}

# Protected industry route prefixes mapped to the module_keys that unlock them
PROTECTED_INDUSTRY_ROUTES: dict[str, tuple[str, ...]] = {
    "/retail": (
        "pos",
        "barcode_management",
        "product_variants",
        "wholesale_pricing",
        "customer_loyalty",
    ),
    "/restaurant": (
        "digital_menu",
        "table_management",
        "restaurant_orders",
        "kitchen_display",
        "recipe_management",
        "ingredient_inventory",
        "restaurant_billing",
    ),
    "/education": (
        "student_management",
        "admission",
        "teacher_management",
        "education_attendance",
        "timetable",
        "examination",
        "results",
        "school_fees",
        "parent_portal",
    ),
    "/healthcare": (
        "patient_management",
        "appointments",
        "doctor_management",
        "medical_records",
        "healthcare_billing",
        "pharmacy_inventory",
        "laboratory_management",
    ),
    "/manufacturing": (
        "raw_materials",
        "bill_of_materials",
        "production_planning",
        "work_orders",
        "quality_control",
        "finished_goods",
    ),
    "/construction": (
        "construction_projects",
        "site_management",
        "equipment_tracking",
        "contractors",
        "project_expenses",
        "progress_tracking",
    ),
    "/hotel": (
        "room_management",
        "reservations",
        "guest_management",
        "housekeeping",
        "hotel_billing",
    ),
    "/transport": (
        "fleet_management",
        "vehicle_management",
        "driver_management",
        "trip_management",
        "fuel_management",
        "fleet_maintenance",
    ),
    "/agriculture": (
        "farm_management",
        "crop_management",
        "harvest_records",
    ),
    "/consultancy": (
        "it_projects",
        "client_management",
        "timesheets",
        "service_tickets",
        "contract_management",
        "service_billing",
    ),
}


@dataclass(frozen=True, slots=True)
class PlatformSeed:
    platform_code: str
    platform_name: str
    description: str
    icon: str
    industry_slug: str | None
    dashboard_route: str
    theme_accent: str
    sort_order: int
    industry_modules: tuple[str, ...]
    shared_modules: tuple[str, ...]
    configuration: dict[str, Any] = field(default_factory=dict)

    @property
    def all_module_keys(self) -> tuple[str, ...]:
        seen: dict[str, None] = {}
        for k in (*self.industry_modules, *self.shared_modules):
            seen[k] = None
        return tuple(seen.keys())


def _cfg(
    *,
    short_label: str,
    customer_term: str,
    widgets: list[str],
    workflows: list[str],
    suite_routes: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "short_label": short_label,
        "terminology": {"customer": customer_term},
        "dashboard_widgets": widgets,
        "supported_workflows": workflows,
        "suite_routes": suite_routes
        if suite_routes is not None
        else ["/projects", "/documents", "/workflows", "/scm", "/bi", "/billing"],
    }


PLATFORM_CATALOG: tuple[PlatformSeed, ...] = (
    PlatformSeed(
        platform_code="retail_erp",
        platform_name="Retail ERP",
        description="Point-of-sale, barcode billing, variants, loyalty, and retail stock ops.",
        icon="ShoppingCart",
        industry_slug="retail_wholesale",
        dashboard_route="/retail",
        theme_accent="#0284c7",
        sort_order=10,
        industry_modules=(
            "pos",
            "barcode_management",
            "product_variants",
            "customer_loyalty",
        ),
        shared_modules=(*CORE_SHARED_MODULES, *COMMERCE_SHARED_MODULES),
        configuration=_cfg(
            short_label="Retail",
            customer_term="Shopper",
            widgets=["Today Sales", "POS Receipts", "Low Stock", "Top Products"],
            workflows=["pos_checkout", "returns_refunds", "stock_replenishment"],
        ),
    ),
    PlatformSeed(
        platform_code="wholesale_erp",
        platform_name="Wholesale ERP",
        description="Bulk distribution, dealer price lists, MOQ orders, and credit control.",
        icon="Boxes",
        industry_slug="retail_wholesale",
        dashboard_route="/retail",
        theme_accent="#0369a1",
        sort_order=20,
        industry_modules=(
            "wholesale_pricing",
            "barcode_management",
            "product_variants",
            "customer_loyalty",
        ),
        shared_modules=(*CORE_SHARED_MODULES, *COMMERCE_SHARED_MODULES),
        configuration=_cfg(
            short_label="Wholesale",
            customer_term="Dealer",
            widgets=["Bulk Orders", "Receivables Aging", "Stock Value", "Dealer Volume"],
            workflows=["wholesale_orders", "credit_limits", "warehouse_dispatch"],
        ),
    ),
    PlatformSeed(
        platform_code="hotel_erp",
        platform_name="Hotel ERP",
        description="Rooms, reservations, guest check-in/out, housekeeping, and hotel billing.",
        icon="BedDouble",
        industry_slug="hotel_hospitality",
        dashboard_route="/hotel",
        theme_accent="#7c3aed",
        sort_order=30,
        industry_modules=(
            "room_management",
            "reservations",
            "guest_management",
            "housekeeping",
            "hotel_billing",
        ),
        shared_modules=(
            *CORE_SHARED_MODULES,
            "customers",
            "suppliers",
            "purchases",
            "inventory",
            "crm",
        ),
        configuration=_cfg(
            short_label="Hotel",
            customer_term="Guest",
            widgets=[
                "Occupancy Rate",
                "Available Rooms",
                "Today's Check-Ins",
                "Today's Check-Outs",
                "Reservations",
                "Revenue Overview",
            ],
            workflows=["room_booking", "check_in_out", "housekeeping_turnaround", "folio_billing"],
            suite_routes=["/documents", "/workflows", "/bi", "/billing"],
        ),
    ),
    PlatformSeed(
        platform_code="school_erp",
        platform_name="School ERP",
        description="Students, admissions, teachers, attendance, timetable, exams, and fees.",
        icon="GraduationCap",
        industry_slug="education_school",
        dashboard_route="/education",
        theme_accent="#2563eb",
        sort_order=40,
        industry_modules=(
            "student_management",
            "admission",
            "teacher_management",
            "education_attendance",
            "timetable",
            "examination",
            "results",
            "school_fees",
            "parent_portal",
        ),
        shared_modules=(*CORE_SHARED_MODULES, "customers", "suppliers", "purchases"),
        configuration=_cfg(
            short_label="School",
            customer_term="Guardian",
            widgets=[
                "Total Students",
                "Total Teachers",
                "Attendance Overview",
                "Today's Classes",
                "Pending Fees",
                "Examination Overview",
            ],
            workflows=["student_admission", "daily_attendance", "exam_results", "fee_collection"],
            suite_routes=["/documents", "/workflows", "/bi", "/billing"],
        ),
    ),
    PlatformSeed(
        platform_code="college_erp",
        platform_name="College ERP",
        description="Programs, semesters, faculty, attendance, examinations, and tuition billing.",
        icon="BookOpen",
        industry_slug="education_school",
        dashboard_route="/education",
        theme_accent="#1d4ed8",
        sort_order=50,
        industry_modules=(
            "student_management",
            "admission",
            "teacher_management",
            "education_attendance",
            "timetable",
            "examination",
            "results",
            "school_fees",
            "parent_portal",
        ),
        shared_modules=(*CORE_SHARED_MODULES, "customers", "suppliers", "purchases"),
        configuration=_cfg(
            short_label="College",
            customer_term="Student",
            widgets=[
                "Enrolled Students",
                "Faculty Count",
                "Attendance Rate",
                "Semester Exams",
                "Tuition Due",
            ],
            workflows=["admissions", "semester_scheduling", "grading", "tuition_billing"],
            suite_routes=["/documents", "/workflows", "/bi", "/billing"],
        ),
    ),
    PlatformSeed(
        platform_code="university_erp",
        platform_name="University ERP",
        description="Multi-department academics, admissions, exams, grading, and fee management.",
        icon="Award",
        industry_slug="education_school",
        dashboard_route="/education",
        theme_accent="#1e40af",
        sort_order=60,
        industry_modules=(
            "student_management",
            "admission",
            "teacher_management",
            "education_attendance",
            "timetable",
            "examination",
            "results",
            "school_fees",
            "parent_portal",
        ),
        shared_modules=(*CORE_SHARED_MODULES, "customers", "suppliers", "purchases"),
        configuration=_cfg(
            short_label="University",
            customer_term="Student",
            widgets=[
                "Total Enrollment",
                "Academic Staff",
                "Exam Schedules",
                "Fee Collection",
                "Department Metrics",
            ],
            workflows=["multi_faculty_admission", "exams_transcripts", "grants_billing"],
            suite_routes=["/projects", "/documents", "/workflows", "/bi", "/billing"],
        ),
    ),
    PlatformSeed(
        platform_code="hospital_erp",
        platform_name="Hospital ERP",
        description=(
            "Patients, doctors, appointments, clinical records, lab, pharmacy, and billing."
        ),
        icon="HeartPulse",
        industry_slug="healthcare_clinic",
        dashboard_route="/healthcare",
        theme_accent="#dc2626",
        sort_order=70,
        industry_modules=(
            "patient_management",
            "appointments",
            "doctor_management",
            "medical_records",
            "healthcare_billing",
            "pharmacy_inventory",
            "laboratory_management",
        ),
        shared_modules=(*CORE_SHARED_MODULES, "customers", "suppliers", "purchases", "inventory"),
        configuration=_cfg(
            short_label="Hospital",
            customer_term="Patient",
            widgets=[
                "Appointments",
                "Patient Registration",
                "Active Doctors",
                "Lab Orders",
                "Billing Overview",
            ],
            workflows=["patient_visit", "lab_requests", "pharmacy_dispense", "medical_billing"],
            suite_routes=["/documents", "/workflows", "/scm", "/bi", "/billing"],
        ),
    ),
    PlatformSeed(
        platform_code="clinic_erp",
        platform_name="Clinic ERP",
        description="Outpatient appointments, doctors, visit records, and clinic billing.",
        icon="Stethoscope",
        industry_slug="healthcare_clinic",
        dashboard_route="/healthcare",
        theme_accent="#e11d48",
        sort_order=80,
        industry_modules=(
            "patient_management",
            "appointments",
            "doctor_management",
            "medical_records",
            "healthcare_billing",
        ),
        shared_modules=(*CORE_SHARED_MODULES, "customers", "suppliers", "purchases"),
        configuration=_cfg(
            short_label="Clinic",
            customer_term="Patient",
            widgets=["Today Appointments", "New Patients", "Doctor Queue", "Clinic Revenue"],
            workflows=["appointment_booking", "clinical_notes", "outpatient_billing"],
            suite_routes=["/documents", "/workflows", "/bi", "/billing"],
        ),
    ),
    PlatformSeed(
        platform_code="pharmacy_erp",
        platform_name="Pharmacy ERP",
        description="Medicine stock, batch/expiry tracking, dispensing, POS, and supplier orders.",
        icon="Pill",
        industry_slug="healthcare_clinic",
        dashboard_route="/healthcare",
        theme_accent="#059669",
        sort_order=90,
        industry_modules=(
            "pharmacy_inventory",
            "healthcare_billing",
            "patient_management",
            "pos",
            "barcode_management",
        ),
        shared_modules=(*CORE_SHARED_MODULES, *COMMERCE_SHARED_MODULES),
        configuration=_cfg(
            short_label="Pharmacy",
            customer_term="Customer",
            widgets=["Daily Sales", "Expiring Batches", "Low Stock", "Supplier Orders"],
            workflows=["prescription_dispense", "batch_expiry", "pos_billing"],
            suite_routes=["/documents", "/scm", "/bi", "/billing"],
        ),
    ),
    PlatformSeed(
        platform_code="restaurant_erp",
        platform_name="Restaurant ERP",
        description=(
            "Tables, digital menu, orders, KDS kitchen screen, recipes, and dining billing."
        ),
        icon="UtensilsCrossed",
        industry_slug="restaurant_cafe",
        dashboard_route="/restaurant",
        theme_accent="#ea580c",
        sort_order=100,
        industry_modules=(
            "digital_menu",
            "table_management",
            "restaurant_orders",
            "kitchen_display",
            "recipe_management",
            "ingredient_inventory",
            "restaurant_billing",
        ),
        shared_modules=(
            *CORE_SHARED_MODULES,
            "customers",
            "suppliers",
            "purchases",
            "inventory",
            "products",
        ),
        configuration=_cfg(
            short_label="Restaurant",
            customer_term="Diner",
            widgets=[
                "Today's Orders",
                "Active Tables",
                "Kitchen Order Status",
                "Daily Sales",
                "Popular Menu Items",
            ],
            workflows=["dine_in_orders", "kds_kitchen_flow", "recipe_deduction", "split_billing"],
            suite_routes=["/documents", "/scm", "/bi", "/billing"],
        ),
    ),
    PlatformSeed(
        platform_code="cafe_erp",
        platform_name="Cafe ERP",
        description="Counter orders, cafe menu, ingredients, recipes, and fast billing.",
        icon="ChefHat",
        industry_slug="restaurant_cafe",
        dashboard_route="/restaurant",
        theme_accent="#d97706",
        sort_order=110,
        industry_modules=(
            "digital_menu",
            "table_management",
            "restaurant_orders",
            "kitchen_display",
            "recipe_management",
            "ingredient_inventory",
            "restaurant_billing",
        ),
        shared_modules=(
            *CORE_SHARED_MODULES,
            "customers",
            "suppliers",
            "purchases",
            "inventory",
            "products",
        ),
        configuration=_cfg(
            short_label="Cafe",
            customer_term="Guest",
            widgets=["Today's Orders", "Active Tables", "Top Drinks", "Daily Sales"],
            workflows=["takeaway_orders", "barista_kds", "ingredient_tracking"],
            suite_routes=["/documents", "/scm", "/bi", "/billing"],
        ),
    ),
    PlatformSeed(
        platform_code="manufacturing_erp",
        platform_name="Manufacturing ERP",
        description="BOM, raw materials, production planning, work orders, QC, and finished goods.",
        icon="Factory",
        industry_slug="manufacturing",
        dashboard_route="/manufacturing",
        theme_accent="#475569",
        sort_order=120,
        industry_modules=(
            "raw_materials",
            "bill_of_materials",
            "production_planning",
            "work_orders",
            "quality_control",
            "finished_goods",
        ),
        shared_modules=(*CORE_SHARED_MODULES, *COMMERCE_SHARED_MODULES),
        configuration=_cfg(
            short_label="Manufacturing",
            customer_term="Buyer",
            widgets=["Active Work Orders", "Raw Stock", "QC Pass Rate", "Finished Output"],
            workflows=["bom_planning", "material_issue", "work_order_completion", "qc_check"],
        ),
    ),
    PlatformSeed(
        platform_code="construction_erp",
        platform_name="Construction ERP",
        description=(
            "Sites, contractors, equipment, project budgets, expenses, and progress tracking."
        ),
        icon="HardHat",
        industry_slug="construction",
        dashboard_route="/construction",
        theme_accent="#ca8a04",
        sort_order=130,
        industry_modules=(
            "construction_projects",
            "site_management",
            "equipment_tracking",
            "contractors",
            "project_expenses",
            "progress_tracking",
        ),
        shared_modules=(
            *CORE_SHARED_MODULES,
            "customers",
            "suppliers",
            "purchases",
            "inventory",
        ),
        configuration=_cfg(
            short_label="Construction",
            customer_term="Client",
            widgets=["Active Sites", "Budget vs Actual", "Contractor Bills", "Milestone Progress"],
            workflows=["site_procurement", "contractor_billing", "milestone_tracking"],
        ),
    ),
    PlatformSeed(
        platform_code="real_estate_erp",
        platform_name="Real Estate ERP",
        description="Property developments, site tracking, contractors, client CRM, and billing.",
        icon="Building2",
        industry_slug="construction",
        dashboard_route="/construction",
        theme_accent="#0f766e",
        sort_order=140,
        industry_modules=(
            "construction_projects",
            "site_management",
            "contractors",
            "project_expenses",
            "progress_tracking",
        ),
        shared_modules=(*CORE_SHARED_MODULES, "customers", "suppliers", "sales", "crm"),
        configuration=_cfg(
            short_label="Real Estate",
            customer_term="Buyer",
            widgets=["Active Projects", "Sales Pipeline", "Receivables", "Site Expenses"],
            workflows=["lead_to_booking", "installment_billing", "project_handover"],
        ),
    ),
    PlatformSeed(
        platform_code="transportation_erp",
        platform_name="Transportation ERP",
        description="Fleet vehicles, drivers, trips, fuel logs, and preventive maintenance.",
        icon="Truck",
        industry_slug="transportation_logistics",
        dashboard_route="/transport",
        theme_accent="#0891b2",
        sort_order=150,
        industry_modules=(
            "fleet_management",
            "vehicle_management",
            "driver_management",
            "trip_management",
            "fuel_management",
            "fleet_maintenance",
        ),
        shared_modules=(*CORE_SHARED_MODULES, "customers", "suppliers", "purchases", "crm"),
        configuration=_cfg(
            short_label="Transport",
            customer_term="Shipper",
            widgets=["Active Trips", "Fleet Availability", "Fuel Spend", "Maintenance Due"],
            workflows=["trip_dispatch", "fuel_logging", "maintenance_alerts"],
        ),
    ),
    PlatformSeed(
        platform_code="logistics_erp",
        platform_name="Logistics ERP",
        description="Multi-warehouse dispatch, fleet trips, drivers, shipments, and SCM ops.",
        icon="Route",
        industry_slug="transportation_logistics",
        dashboard_route="/transport",
        theme_accent="#0e7490",
        sort_order=160,
        industry_modules=(
            "fleet_management",
            "vehicle_management",
            "driver_management",
            "trip_management",
            "fuel_management",
            "fleet_maintenance",
        ),
        shared_modules=(*CORE_SHARED_MODULES, *COMMERCE_SHARED_MODULES),
        configuration=_cfg(
            short_label="Logistics",
            customer_term="Client",
            widgets=["Shipments In Transit", "Fleet Utilization", "Warehouse Stock", "OTD %"],
            workflows=["dispatch_tracking", "warehouse_transfers", "freight_billing"],
        ),
    ),
    PlatformSeed(
        platform_code="agriculture_erp",
        platform_name="Agriculture ERP",
        description="Farms, land plots, crop cycles, harvest records, and input inventory.",
        icon="Sprout",
        industry_slug="agriculture",
        dashboard_route="/agriculture",
        theme_accent="#16a34a",
        sort_order=170,
        industry_modules=(
            "farm_management",
            "crop_management",
            "harvest_records",
        ),
        shared_modules=(*CORE_SHARED_MODULES, *COMMERCE_SHARED_MODULES),
        configuration=_cfg(
            short_label="Agriculture",
            customer_term="Buyer",
            widgets=["Active Farms", "Planted Crops", "Harvest Yield", "Input Stock"],
            workflows=["crop_cycle", "harvest_logging", "produce_sales"],
        ),
    ),
    PlatformSeed(
        platform_code="it_company_erp",
        platform_name="IT Company ERP",
        description=(
            "Software delivery projects, clients, timesheets, tickets, contracts, and billing."
        ),
        icon="Briefcase",
        industry_slug="it_consultancy",
        dashboard_route="/consultancy",
        theme_accent="#4f46e5",
        sort_order=180,
        industry_modules=(
            "it_projects",
            "client_management",
            "timesheets",
            "service_tickets",
            "contract_management",
            "service_billing",
        ),
        shared_modules=(*CORE_SHARED_MODULES, "customers", "suppliers", "sales", "crm"),
        configuration=_cfg(
            short_label="IT Company",
            customer_term="Client",
            widgets=["Active Projects", "Billable Hours", "Open Tickets", "Retainer Revenue"],
            workflows=["project_delivery", "timesheet_approval", "retainer_invoicing"],
        ),
    ),
    PlatformSeed(
        platform_code="consultancy_erp",
        platform_name="Consultancy ERP",
        description="Client engagements, contracts, timesheets, advisory projects, and billing.",
        icon="Presentation",
        industry_slug="it_consultancy",
        dashboard_route="/consultancy",
        theme_accent="#6366f1",
        sort_order=190,
        industry_modules=(
            "it_projects",
            "client_management",
            "timesheets",
            "service_tickets",
            "contract_management",
            "service_billing",
        ),
        shared_modules=(*CORE_SHARED_MODULES, "customers", "suppliers", "sales", "crm"),
        configuration=_cfg(
            short_label="Consultancy",
            customer_term="Client",
            widgets=["Active Engagements", "Billable Utilization", "Contracts", "Receivables"],
            workflows=["proposal_to_contract", "time_billing", "milestone_invoicing"],
        ),
    ),
    PlatformSeed(
        platform_code="general_business_erp",
        platform_name="General Business ERP",
        description="Core finance, sales, purchasing, inventory, CRM, HR, and reporting workspace.",
        icon="LayoutDashboard",
        industry_slug=None,
        dashboard_route="/dashboard",
        theme_accent="#334155",
        sort_order=200,
        industry_modules=(),
        shared_modules=(*CORE_SHARED_MODULES, *COMMERCE_SHARED_MODULES),
        configuration=_cfg(
            short_label="General ERP",
            customer_term="Customer",
            widgets=["Revenue", "Expenses", "Receivables", "Inventory Value", "Sales Pipeline"],
            workflows=["sales_to_cash", "procure_to_pay", "accounting_close"],
        ),
    ),
)

PLATFORM_BY_CODE: dict[str, PlatformSeed] = {p.platform_code: p for p in PLATFORM_CATALOG}
