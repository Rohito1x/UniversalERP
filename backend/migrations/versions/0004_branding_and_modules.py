"""Phase 4 dynamic branding engine, universal module registry, and industry defaults.

Revision ID: 0004_branding_and_modules
Revises: 0003_business_onboarding
Create Date: 2026-12-22 18:00:00+00:00
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_branding_and_modules"
down_revision: str | Sequence[str] | None = "0003_business_onboarding"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RLS_TABLES = (
    "tenant_branding",
    "tenant_industries",
    "tenant_modules",
    "module_activation_history",
)


def _seed_id(key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_DNS, f"universal-erp.seed.{key}")


def _seed_catalog() -> None:
    conn = op.get_bind()

    # (key, name, description, category, is_core, min_plan, route, icon, group, sort)
    modules: list[tuple[str, str, str, str, bool, str, str, str, str, int]] = [
        # Core modules
        ("dashboard", "Dashboard", "Business KPIs and workspace overview", "core", True, "free", "/dashboard", "LayoutDashboard", "Core", 10),
        ("business_profile", "Business Profile", "Legal identity, logo, and branch details", "core", True, "free", "/onboarding/status", "Building2", "Core", 20),
        ("products", "Products", "Product and service catalog", "core", True, "free", "/modules/products", "Package", "Operations", 30),
        ("customers", "Customers", "Customer accounts and credit profiles", "core", True, "free", "/modules/customers", "Users", "CRM", 40),
        ("suppliers", "Suppliers", "Vendor profiles and supplier statements", "core", True, "free", "/modules/suppliers", "Truck", "CRM", 45),
        ("crm", "CRM", "Leads, pipeline, and customer relations", "core", False, "free", "/modules/crm", "Contact", "CRM", 50),
        ("sales", "Sales", "Quotations, sales orders, and billing", "core", True, "free", "/modules/sales", "ShoppingCart", "Operations", 60),
        ("purchases", "Purchases", "Purchase orders and goods receiving", "core", True, "free", "/modules/purchases", "ShoppingBag", "Operations", 65),
        ("inventory", "Inventory", "Warehouses, stock balances, and movements", "core", True, "free", "/modules/inventory", "Boxes", "Operations", 70),
        ("tax_config", "Tax Configuration", "Country tax rules and effective dates", "core", True, "free", "/modules/tax-config", "Percent", "Finance", 75),
        ("invoicing", "Invoicing", "Automatic sequential invoicing and PDFs", "core", True, "free", "/modules/invoicing", "FileText", "Finance", 80),
        ("expenses", "Expenses", "Operating expense tracking and approvals", "core", True, "free", "/modules/expenses", "Receipt", "Finance", 85),
        ("accounting", "Accounting", "Double-entry ledger and financial statements", "core", True, "free", "/modules/accounting", "BookOpen", "Finance", 90),
        ("reports", "Reports", "Financial and operational analytics", "core", True, "free", "/modules/reports", "BarChart3", "Analytics", 95),
        ("employees", "Employees", "Staff records, attendance, and leave", "core", False, "free", "/modules/employees", "UserCheck", "Workforce", 100),
        ("payroll", "Payroll", "Salary structures, runs, and payslips", "operations", False, "professional", "/modules/payroll", "Wallet", "Workforce", 105),
        ("notifications", "Notifications", "In-app and channel alerts", "core", True, "free", "/modules/notifications", "Bell", "System", 110),
        ("settings", "Settings", "Workspace branding, modules, and settings", "core", True, "free", "/settings/branding", "Settings", "System", 120),
        # Retail & Wholesale
        ("pos", "Point of Sale", "Fast retail checkout and receipt printing", "retail", False, "starter", "/modules/pos", "ScanLine", "Retail", 200),
        ("barcode_management", "Barcode Management", "SKU barcodes and scanner labels", "retail", False, "free", "/modules/barcode", "Barcode", "Retail", 205),
        ("product_variants", "Product Variants", "Sizes, colors, and option matrices", "retail", False, "starter", "/modules/variants", "Layers", "Retail", 210),
        ("wholesale_pricing", "Wholesale Pricing", "Tiered B2B and dealer price lists", "retail", False, "professional", "/modules/wholesale", "Tags", "Retail", 215),
        ("customer_loyalty", "Customer Loyalty", "Points, rewards, and repeat offers", "retail", False, "professional", "/modules/loyalty", "Award", "Retail", 220),
        # Restaurant & Cafe
        ("digital_menu", "Digital Menu", "Food categories, items, and modifiers", "restaurant", False, "free", "/modules/menu", "UtensilsCrossed", "Restaurant", 230),
        ("table_management", "Table Management", "Floor tables and reservations", "restaurant", False, "free", "/modules/tables", "Grid3x3", "Restaurant", 235),
        ("restaurant_orders", "Food Ordering", "Dine-in, takeaway, and delivery orders", "restaurant", False, "free", "/modules/restaurant-orders", "ClipboardList", "Restaurant", 240),
        ("kitchen_display", "Kitchen Display", "KOT queue and kitchen display screen", "restaurant", False, "starter", "/modules/kds", "ChefHat", "Restaurant", 245),
        ("recipe_management", "Recipe Management", "Dish recipes and food costing", "restaurant", False, "professional", "/modules/recipes", "BookMarked", "Restaurant", 250),
        ("ingredient_inventory", "Ingredient Inventory", "Kitchen raw ingredients and wastage", "restaurant", False, "free", "/modules/ingredients", "Wheat", "Restaurant", 255),
        ("restaurant_billing", "Restaurant Billing", "Table split bills and dining invoices", "restaurant", False, "free", "/modules/restaurant-billing", "CreditCard", "Restaurant", 260),
        # Education
        ("student_management", "Student Management", "Student profiles and records", "education", False, "free", "/modules/students", "GraduationCap", "Education", 270),
        ("admission", "Admissions", "Student enrollment and intake workflows", "education", False, "free", "/modules/admissions", "UserPlus", "Education", 275),
        ("teacher_management", "Teacher Management", "Faculty profiles and assignments", "education", False, "free", "/modules/teachers", "Presentation", "Education", 280),
        ("education_attendance", "Attendance", "Student and teacher daily attendance", "education", False, "free", "/modules/edu-attendance", "CalendarCheck", "Education", 285),
        ("timetable", "Timetable", "Class schedules and room allocation", "education", False, "free", "/modules/timetable", "Calendar", "Education", 290),
        ("examination", "Examination", "Exam schedules and marks entry", "education", False, "free", "/modules/examinations", "ClipboardPen", "Education", 295),
        ("results", "Results & Report Cards", "Grading and student report cards", "education", False, "free", "/modules/results", "FileCheck2", "Education", 300),
        ("school_fees", "School Fees", "Fee schedules, invoices, and receipts", "education", False, "free", "/modules/school-fees", "Banknote", "Education", 305),
        ("parent_portal", "Parent Portal", "Parent access for attendance and fees", "education", False, "starter", "/modules/parent-portal", "UsersRound", "Education", 310),
        # Healthcare
        ("patient_management", "Patient Management", "Patient intake and profiles", "healthcare", False, "free", "/modules/patients", "HeartPulse", "Healthcare", 320),
        ("appointments", "Appointments", "Doctor scheduling and clinic queues", "healthcare", False, "free", "/modules/appointments", "CalendarClock", "Healthcare", 325),
        ("doctor_management", "Doctor Management", "Clinician profiles and specialties", "healthcare", False, "free", "/modules/doctors", "Stethoscope", "Healthcare", 330),
        ("medical_records", "Medical Records", "Restricted consultations and prescriptions", "healthcare", False, "starter", "/modules/medical-records", "FileHeart", "Healthcare", 335),
        ("healthcare_billing", "Medical Billing", "Consultation and procedure billing", "healthcare", False, "free", "/modules/healthcare-billing", "ReceiptText", "Healthcare", 340),
        ("pharmacy_inventory", "Pharmacy Inventory", "Batch and expiry controlled medicine stock", "healthcare", False, "starter", "/modules/pharmacy", "Pill", "Healthcare", 345),
        ("laboratory_management", "Laboratory", "Lab orders, samples, and test reports", "healthcare", False, "professional", "/modules/lab", "FlaskConical", "Healthcare", 350),
        # Manufacturing
        ("raw_materials", "Raw Materials", "Input materials and lot tracking", "manufacturing", False, "free", "/modules/raw-materials", "Boxes", "Manufacturing", 360),
        ("bill_of_materials", "Bill of Materials", "Multi-level BOM definitions", "manufacturing", False, "free", "/modules/bom", "GitBranch", "Manufacturing", 365),
        ("production_planning", "Production Planning", "Schedules and capacity planning", "manufacturing", False, "starter", "/modules/production-plan", "CalendarRange", "Manufacturing", 370),
        ("work_orders", "Work Orders", "Shop-floor production orders", "manufacturing", False, "free", "/modules/work-orders", "Factory", "Manufacturing", 375),
        ("quality_control", "Quality Control", "Inspections and batch release checks", "manufacturing", False, "starter", "/modules/qc", "BadgeCheck", "Manufacturing", 380),
        ("finished_goods", "Finished Goods", "Production output stock receipt", "manufacturing", False, "free", "/modules/finished-goods", "PackageCheck", "Manufacturing", 385),
        # Construction
        ("construction_projects", "Construction Projects", "Project estimates and milestones", "construction", False, "free", "/modules/construction-projects", "HardHat", "Construction", 390),
        ("site_management", "Site Management", "Site logs and material requests", "construction", False, "free", "/modules/sites", "MapPin", "Construction", 395),
        ("equipment_tracking", "Equipment Tracking", "Heavy machinery usage and logs", "construction", False, "starter", "/modules/equipment", "Wrench", "Construction", 400),
        ("contractors", "Contractors", "Sub-contractors and worker records", "construction", False, "free", "/modules/contractors", "Users", "Construction", 405),
        ("project_expenses", "Project Expenses", "Job-costed site expenses", "construction", False, "free", "/modules/project-expenses", "Receipt", "Construction", 410),
        ("progress_tracking", "Progress Tracking", "Completion tracking and BOQ status", "construction", False, "starter", "/modules/progress", "TrendingUp", "Construction", 415),
        # Hotel & Hospitality
        ("room_management", "Room Management", "Rooms, types, and rates", "hotel", False, "free", "/modules/rooms", "BedDouble", "Hospitality", 420),
        ("reservations", "Reservations", "Bookings, check-in, and check-out", "hotel", False, "free", "/modules/reservations", "CalendarCheck", "Hospitality", 425),
        ("guest_management", "Guest Management", "Guest registry and stay history", "hotel", False, "free", "/modules/guests", "User", "Hospitality", 430),
        ("housekeeping", "Housekeeping", "Cleaning tasks and room readiness", "hotel", False, "free", "/modules/housekeeping", "Sparkles", "Hospitality", 435),
        ("hotel_billing", "Hotel Billing", "Room folios and combined dining bills", "hotel", False, "free", "/modules/hotel-billing", "CreditCard", "Hospitality", 440),
        # Transportation & Logistics
        ("fleet_management", "Fleet Management", "Fleet overview and route planning", "transportation", False, "free", "/modules/fleet", "Truck", "Logistics", 450),
        ("vehicle_management", "Vehicles", "Vehicle registration and compliance", "transportation", False, "free", "/modules/vehicles", "Car", "Logistics", 455),
        ("driver_management", "Drivers", "Driver profiles and licenses", "transportation", False, "free", "/modules/drivers", "IdCard", "Logistics", 460),
        ("trip_management", "Trips", "Dispatches, deliveries, and trip logs", "transportation", False, "free", "/modules/trips", "Route", "Logistics", 465),
        ("fuel_management", "Fuel Management", "Fuel logs and efficiency tracking", "transportation", False, "free", "/modules/fuel", "Fuel", "Logistics", 470),
        ("fleet_maintenance", "Maintenance", "Preventive service and repair logs", "transportation", False, "starter", "/modules/maintenance", "Wrench", "Logistics", 475),
        # Agriculture
        ("farm_management", "Farm Management", "Plots, fields, and farm records", "agriculture", False, "free", "/modules/farms", "Sprout", "Agriculture", 480),
        ("crop_management", "Crop Management", "Planting schedules and crop cycles", "agriculture", False, "free", "/modules/crops", "Leaf", "Agriculture", 485),
        ("harvest_records", "Harvest Records", "Yield output and input costing", "agriculture", False, "free", "/modules/harvests", "Wheat", "Agriculture", 490),
        # IT & Consultancy
        ("it_projects", "Projects & Tasks", "Deliverables, sprints, and task boards", "it_consultancy", False, "free", "/modules/it-projects", "Kanban", "Consultancy", 500),
        ("client_management", "Clients", "Client accounts and retainers", "it_consultancy", False, "free", "/modules/clients", "Briefcase", "Consultancy", 505),
        ("timesheets", "Timesheets", "Billable hours and project tracking", "it_consultancy", False, "free", "/modules/timesheets", "Clock", "Consultancy", 510),
        ("service_tickets", "Service Tickets", "Support tickets and SLAs", "it_consultancy", False, "starter", "/modules/tickets", "LifeBuoy", "Consultancy", 515),
        ("contract_management", "Contracts", "SOWs, renewals, and recurring billing", "it_consultancy", False, "starter", "/modules/contracts", "FileSignature", "Consultancy", 520),
        ("service_billing", "Service Billing", "Retainer and timesheet invoicing", "it_consultancy", False, "free", "/modules/service-billing", "ReceiptText", "Consultancy", 525),
    ]

    for key, name, desc, cat, is_core, min_plan, route, icon, group, sort in modules:
        conn.execute(
            sa.text(
                """
                INSERT INTO module_registry
                    (id, module_key, module_name, description, category, version, is_core, is_active,
                     min_plan_tier, route_path, icon_name, nav_group, sort_order, configuration_schema)
                VALUES
                    (:id, :key, :name, :desc, :cat, '1.0.0', :is_core, true,
                     :min_plan, :route, :icon, :grp, :sort, '{}'::jsonb)
                ON CONFLICT (module_key) DO NOTHING
                """
            ),
            {
                "id": _seed_id(f"module.{key}"),
                "key": key,
                "name": name,
                "desc": desc,
                "cat": cat,
                "is_core": is_core,
                "min_plan": min_plan,
                "route": route,
                "icon": icon,
                "grp": group,
                "sort": sort,
            },
        )

    # Directed acyclic dependencies (module_key -> depends_on_key)
    deps: list[tuple[str, str, str]] = [
        ("pos", "sales", "required"),
        ("pos", "products", "required"),
        ("pos", "inventory", "required"),
        ("wholesale_pricing", "sales", "required"),
        ("wholesale_pricing", "products", "required"),
        ("product_variants", "products", "required"),
        ("barcode_management", "products", "required"),
        ("customer_loyalty", "customers", "required"),
        ("restaurant_billing", "sales", "required"),
        ("restaurant_billing", "products", "required"),
        ("restaurant_billing", "tax_config", "required"),
        ("restaurant_orders", "digital_menu", "required"),
        ("kitchen_display", "restaurant_orders", "required"),
        ("kitchen_display", "digital_menu", "required"),
        ("recipe_management", "ingredient_inventory", "required"),
        ("school_fees", "student_management", "required"),
        ("examination", "student_management", "required"),
        ("results", "examination", "required"),
        ("parent_portal", "student_management", "required"),
        ("medical_records", "patient_management", "required"),
        ("appointments", "patient_management", "required"),
        ("appointments", "doctor_management", "required"),
        ("healthcare_billing", "patient_management", "required"),
        ("healthcare_billing", "invoicing", "required"),
        ("pharmacy_inventory", "inventory", "required"),
        ("laboratory_management", "patient_management", "required"),
        ("bill_of_materials", "raw_materials", "required"),
        ("work_orders", "bill_of_materials", "required"),
        ("production_planning", "work_orders", "required"),
        ("quality_control", "work_orders", "required"),
        ("finished_goods", "inventory", "required"),
        ("project_expenses", "construction_projects", "required"),
        ("site_management", "construction_projects", "required"),
        ("progress_tracking", "construction_projects", "required"),
        ("reservations", "room_management", "required"),
        ("housekeeping", "room_management", "required"),
        ("hotel_billing", "reservations", "required"),
        ("hotel_billing", "invoicing", "required"),
        ("trip_management", "vehicle_management", "required"),
        ("trip_management", "driver_management", "required"),
        ("fuel_management", "vehicle_management", "required"),
        ("fleet_maintenance", "vehicle_management", "required"),
        ("crop_management", "farm_management", "required"),
        ("harvest_records", "crop_management", "required"),
        ("timesheets", "it_projects", "required"),
        ("service_billing", "client_management", "required"),
        ("service_billing", "invoicing", "required"),
        ("payroll", "employees", "required"),
        ("payroll", "accounting", "required"),
    ]
    for mod_key, dep_key, dep_type in deps:
        conn.execute(
            sa.text(
                """
                INSERT INTO module_dependencies (id, module_id, dependency_module_id, dependency_type)
                VALUES (:id, :mid, :did, :dtype)
                ON CONFLICT (module_id, dependency_module_id) DO NOTHING
                """
            ),
            {
                "id": _seed_id(f"moddep.{mod_key}.{dep_key}"),
                "mid": _seed_id(f"module.{mod_key}"),
                "did": _seed_id(f"module.{dep_key}"),
                "dtype": dep_type,
            },
        )

    # Industry default module mappings (reusing Phase 3 `industries` seeded UUIDs!)
    industry_defaults: dict[str, list[str]] = {
        "retail_wholesale": ["pos", "barcode_management", "sales", "purchases", "inventory", "customers", "products"],
        "restaurant_cafe": ["digital_menu", "table_management", "restaurant_orders", "kitchen_display", "ingredient_inventory", "restaurant_billing", "inventory", "sales"],
        "education_school": ["student_management", "admission", "teacher_management", "education_attendance", "timetable", "examination", "results", "school_fees"],
        "healthcare_clinic": ["patient_management", "appointments", "doctor_management", "healthcare_billing", "inventory"],
        "manufacturing": ["raw_materials", "bill_of_materials", "work_orders", "finished_goods", "inventory", "purchases", "sales"],
        "construction": ["construction_projects", "site_management", "contractors", "project_expenses", "inventory", "purchases"],
        "hotel_hospitality": ["room_management", "reservations", "guest_management", "housekeeping", "hotel_billing", "invoicing"],
        "transportation_logistics": ["fleet_management", "vehicle_management", "driver_management", "trip_management", "fuel_management", "expenses"],
        "agriculture": ["farm_management", "crop_management", "harvest_records", "inventory", "sales"],
        "it_consultancy": ["it_projects", "client_management", "timesheets", "service_billing", "crm", "employees"],
    }
    for ind_slug, mod_keys in industry_defaults.items():
        ind_id = _seed_id(f"industry.{ind_slug}")
        for mk in mod_keys:
            conn.execute(
                sa.text(
                    """
                    INSERT INTO industry_module_defaults (id, industry_id, module_id, is_default, is_required)
                    VALUES (:id, :ind_id, :mod_id, true, false)
                    ON CONFLICT (industry_id, module_id) DO NOTHING
                    """
                ),
                {
                    "id": _seed_id(f"indmod.{ind_slug}.{mk}"),
                    "ind_id": ind_id,
                    "mod_id": _seed_id(f"module.{mk}"),
                },
            )


def upgrade() -> None:
    # 1. Extend existing tables cleanly (reuse Phase 2 tenants & Phase 3 industries!)
    op.add_column(
        "tenants",
        sa.Column("plan_tier", sa.String(length=32), server_default="free", nullable=False),
    )
    op.create_check_constraint(
        "ck_tenants_plan_tier_valid",
        "tenants",
        "plan_tier IN ('free', 'starter', 'professional', 'enterprise', 'custom')",
    )

    op.add_column(
        "industries",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    )
    op.add_column(
        "industries",
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
    )

    # 2. Global registry tables
    op.create_table(
        "module_registry",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("module_key", sa.String(length=64), nullable=False),
        sa.Column("module_name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.String(length=500), server_default="", nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("version", sa.String(length=32), server_default="1.0.0", nullable=False),
        sa.Column("is_core", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("min_plan_tier", sa.String(length=32), server_default="free", nullable=False),
        sa.Column("route_path", sa.String(length=120), nullable=True),
        sa.Column("icon_name", sa.String(length=64), nullable=True),
        sa.Column("nav_group", sa.String(length=64), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="100", nullable=False),
        sa.Column("required_permission", sa.String(length=80), nullable=True),
        sa.Column("configuration_schema", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "min_plan_tier IN ('free', 'starter', 'professional', 'enterprise', 'custom')",
            name="ck_module_registry_min_plan_tier_valid",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_module_registry"),
        sa.UniqueConstraint("module_key", name="uq_module_registry_module_key"),
    )
    op.create_index("ix_module_registry_module_key", "module_registry", ["module_key"], unique=True)
    op.create_index("ix_module_registry_category", "module_registry", ["category"])

    op.create_table(
        "industry_module_defaults",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("industry_id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("is_required", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["industry_id"], ["industries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["module_id"], ["module_registry.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_industry_module_defaults"),
        sa.UniqueConstraint("industry_id", "module_id", name="uq_industry_module_default"),
    )
    op.create_index("ix_industry_module_defaults_industry_id", "industry_module_defaults", ["industry_id"])
    op.create_index("ix_industry_module_defaults_module_id", "industry_module_defaults", ["module_id"])

    op.create_table(
        "module_dependencies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("dependency_module_id", sa.Uuid(), nullable=False),
        sa.Column("dependency_type", sa.String(length=32), server_default="required", nullable=False),
        sa.CheckConstraint("module_id <> dependency_module_id", name="ck_module_dependencies_no_self_dependency"),
        sa.CheckConstraint("dependency_type IN ('required', 'recommended')", name="ck_module_dependencies_dependency_type_valid"),
        sa.ForeignKeyConstraint(["module_id"], ["module_registry.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dependency_module_id"], ["module_registry.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_module_dependencies"),
        sa.UniqueConstraint("module_id", "dependency_module_id", name="uq_module_dependency_pair"),
    )
    op.create_index("ix_module_dependencies_module_id", "module_dependencies", ["module_id"])
    op.create_index("ix_module_dependencies_dependency_module_id", "module_dependencies", ["dependency_module_id"])

    # 3. Tenant-owned branding & module activation tables (FORCE RLS)
    op.create_table(
        "tenant_branding",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("logo_id", sa.Uuid(), nullable=True),
        sa.Column("primary_color", sa.String(length=7), nullable=False),
        sa.Column("secondary_color", sa.String(length=7), nullable=False),
        sa.Column("accent_color", sa.String(length=7), nullable=False),
        sa.Column("background_color", sa.String(length=7), nullable=False),
        sa.Column("surface_color", sa.String(length=7), nullable=False),
        sa.Column("sidebar_color", sa.String(length=7), nullable=False),
        sa.Column("header_color", sa.String(length=7), nullable=False),
        sa.Column("text_color", sa.String(length=7), nullable=False),
        sa.Column("muted_color", sa.String(length=7), nullable=False),
        sa.Column("border_color", sa.String(length=7), nullable=False),
        sa.Column("light_theme", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("dark_theme", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("extracted_palette", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("theme_mode", sa.String(length=16), server_default="system", nullable=False),
        sa.Column("theme_source", sa.String(length=16), server_default="default", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("theme_mode IN ('light', 'dark', 'system')", name="ck_tenant_branding_theme_mode_valid"),
        sa.CheckConstraint("theme_source IN ('auto', 'manual', 'default')", name="ck_tenant_branding_theme_source_valid"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["logo_id"], ["business_logos.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_branding"),
        sa.UniqueConstraint("tenant_id", name="uq_tenant_branding_tenant_id"),
    )
    op.create_index("ix_tenant_branding_tenant_id", "tenant_branding", ["tenant_id"])

    op.create_table(
        "tenant_industries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("industry_id", sa.Uuid(), nullable=False),
        sa.Column("is_primary", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["industry_id"], ["industries.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_industries"),
        sa.UniqueConstraint("tenant_id", "industry_id", name="uq_tenant_industry"),
    )
    op.create_index("ix_tenant_industries_tenant_id", "tenant_industries", ["tenant_id"])
    op.create_index("ix_tenant_industries_industry_id", "tenant_industries", ["industry_id"])

    op.create_table(
        "tenant_modules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.Column("activation_source", sa.String(length=32), server_default="manual", nullable=False),
        sa.Column("activated_by", sa.Uuid(), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("configuration", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.CheckConstraint("status IN ('active', 'inactive')", name="ck_tenant_modules_status_valid"),
        sa.CheckConstraint(
            "activation_source IN ('auto_industry', 'auto_dependency', 'manual', 'core_default')",
            name="ck_tenant_modules_activation_source_valid",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["module_id"], ["module_registry.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["activated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_modules"),
        sa.UniqueConstraint("tenant_id", "module_id", name="uq_tenant_module"),
    )
    op.create_index("ix_tenant_modules_tenant_id", "tenant_modules", ["tenant_id"])
    op.create_index("ix_tenant_modules_module_id", "tenant_modules", ["module_id"])
    op.create_index("ix_tenant_modules_tenant_status", "tenant_modules", ["tenant_id", "status"])

    op.create_table(
        "module_activation_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", sa.String(length=24), nullable=True),
        sa.Column("new_status", sa.String(length=24), nullable=False),
        sa.Column("performed_by", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["module_id"], ["module_registry.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["performed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_module_activation_history"),
    )
    op.create_index("ix_module_activation_history_tenant_id", "module_activation_history", ["tenant_id"])
    op.create_index("ix_module_activation_history_module_id", "module_activation_history", ["module_id"])
    op.create_index("ix_mod_act_hist_tenant_created", "module_activation_history", ["tenant_id", "created_at"])

    # 4. Seed catalogue, dependencies & industry defaults
    _seed_catalog()

    # 5. Grants & FORCE RLS
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
                    industries, module_registry, industry_module_defaults, module_dependencies,
                    tenant_branding, tenant_industries, tenant_modules, module_activation_history
                TO erp_app;
            END IF;
        END
        $$;
        """
    )

    # Protect global registry tables so ONLY verified platform admins can write them!
    for global_tbl in ("industries", "module_registry", "industry_module_defaults", "module_dependencies"):
        op.execute(f"ALTER TABLE {global_tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {global_tbl} FORCE ROW LEVEL SECURITY;")
        op.execute(f"CREATE POLICY {global_tbl}_read_all ON {global_tbl} FOR SELECT USING (true);")
        op.execute(
            f"CREATE POLICY {global_tbl}_admin_insert ON {global_tbl} FOR INSERT WITH CHECK (app_is_platform_admin());"
        )
        op.execute(
            f"CREATE POLICY {global_tbl}_admin_update ON {global_tbl} FOR UPDATE USING (app_is_platform_admin()) WITH CHECK (app_is_platform_admin());"
        )
        op.execute(
            f"CREATE POLICY {global_tbl}_admin_delete ON {global_tbl} FOR DELETE USING (app_is_platform_admin());"
        )

    for table in _RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"CREATE POLICY {table}_select_policy ON {table} FOR SELECT USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )
        op.execute(
            f"CREATE POLICY {table}_insert_policy ON {table} FOR INSERT WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )
        op.execute(
            f"CREATE POLICY {table}_update_policy ON {table} FOR UPDATE USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin()) WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )
        op.execute(
            f"CREATE POLICY {table}_delete_policy ON {table} FOR DELETE USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )


def downgrade() -> None:
    for table in _RLS_TABLES:
        for action in ("select", "insert", "update", "delete"):
            op.execute(f"DROP POLICY IF EXISTS {table}_{action}_policy ON {table};")
        op.drop_table(table)

    for global_tbl in ("module_dependencies", "industry_module_defaults", "module_registry", "industries"):
        op.execute(f"DROP POLICY IF EXISTS {global_tbl}_read_all ON {global_tbl};")
        op.execute(f"DROP POLICY IF EXISTS {global_tbl}_admin_insert ON {global_tbl};")
        op.execute(f"DROP POLICY IF EXISTS {global_tbl}_admin_update ON {global_tbl};")
        op.execute(f"DROP POLICY IF EXISTS {global_tbl}_admin_delete ON {global_tbl};")
        op.execute(f"ALTER TABLE {global_tbl} DISABLE ROW LEVEL SECURITY;")

    op.drop_table("module_dependencies")
    op.drop_table("industry_module_defaults")
    op.drop_table("module_registry")
    op.drop_column("industries", "updated_at")
    op.drop_column("industries", "created_at")
    op.drop_constraint("ck_tenants_plan_tier_valid", "tenants", type_="check")
    op.drop_column("tenants", "plan_tier")
