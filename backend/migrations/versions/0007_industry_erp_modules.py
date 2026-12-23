"""Phase 7 industry-specific ERP modules (7A Retail through 7J IT & Consultancy).

Revision ID: 0007_industry_erp_modules
Revises: 0006_accounting_tax_invoicing
Create Date: 2026-12-23 06:30:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import CreateTable

from app.industries.agriculture import models as _agri_m
from app.industries.config import IndustryConfig
from app.industries.construction import models as _const_m
from app.industries.consultancy import models as _cons_m
from app.industries.education import models as _edu_m
from app.industries.healthcare import models as _hc_m
from app.industries.hotel import models as _hotel_m
from app.industries.manufacturing import models as _mfg_m
from app.industries.restaurant import models as _rest_m
from app.industries.retail import models as _retail_m
from app.industries.transport import models as _trans_m

revision: str = "0007_industry_erp_modules"
down_revision: str | Sequence[str] | None = "0006_accounting_tax_invoicing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORDERED_MODELS = (
    IndustryConfig,
    # 7A Retail
    _retail_m.RetailOutlet,
    _retail_m.PosTerminal,
    _retail_m.PosSession,
    _retail_m.PosTransaction,
    _retail_m.RetailPriceList,
    _retail_m.RetailPriceListItem,
    _retail_m.RetailDealer,
    # 7B Restaurant
    _rest_m.RestaurantFloor,
    _rest_m.RestaurantTable,
    _rest_m.KitchenStation,
    _rest_m.RestaurantMenuCategory,
    _rest_m.RestaurantMenuItem,
    _rest_m.Recipe,
    _rest_m.RecipeIngredient,
    _rest_m.RestaurantReservation,
    _rest_m.RestaurantOrder,
    _rest_m.RestaurantOrderItem,
    _rest_m.KitchenOrderStatusHistory,
    # 7C Education
    _edu_m.AcademicYear,
    _edu_m.EduClass,
    _edu_m.EduSection,
    _edu_m.EduSubject,
    _edu_m.EduTeacher,
    _edu_m.Student,
    _edu_m.Guardian,
    _edu_m.StudentGuardian,
    _edu_m.StudentEnrollment,
    _edu_m.AttendanceRecord,
    _edu_m.TimetableEntry,
    _edu_m.GradeScale,
    _edu_m.ExaminationRecord,
    _edu_m.ExaminationMark,
    _edu_m.FeeStructure,
    _edu_m.StudentFeePayment,
    # 7D Healthcare
    _hc_m.HealthcareDepartment,
    _hc_m.Doctor,
    _hc_m.Patient,
    _hc_m.Appointment,
    _hc_m.ClinicalVisit,
    _hc_m.Prescription,
    _hc_m.LaboratoryRequest,
    _hc_m.LaboratoryResult,
    _hc_m.PatientDocument,
    _hc_m.ClinicalAccessLog,
    # 7E Manufacturing
    _mfg_m.BillOfMaterials,
    _mfg_m.BomItem,
    _mfg_m.ProductionOrder,
    _mfg_m.ProductionMaterial,
    _mfg_m.ProductionOutput,
    _mfg_m.QualityInspection,
    # 7F Construction
    _const_m.ConstructionProject,
    _const_m.ProjectSite,
    _const_m.ProjectTask,
    _const_m.ProjectBudget,
    _const_m.ProjectMilestone,
    _const_m.ProjectMaterial,
    _const_m.ProjectExpense,
    # 7G Hotel
    _hotel_m.HotelProperty,
    _hotel_m.RoomCategory,
    _hotel_m.HotelRoom,
    _hotel_m.GuestProfile,
    _hotel_m.HotelReservation,
    _hotel_m.HousekeepingTask,
    # 7H Transport
    _trans_m.Vehicle,
    _trans_m.Driver,
    _trans_m.Trip,
    _trans_m.FuelRecord,
    _trans_m.VehicleMaintenance,
    # 7I Agriculture
    _agri_m.Farm,
    _agri_m.FarmPlot,
    _agri_m.CropRecord,
    _agri_m.HarvestRecord,
    _agri_m.AgriculturalActivity,
    # 7J Consultancy
    _cons_m.ServiceProject,
    _cons_m.ServiceTask,
    _cons_m.ServiceContract,
    _cons_m.Timesheet,
    _cons_m.SupportTicket,
)

_APPEND_ONLY_TABLES = frozenset(
    {
        "clinical_access_logs",
        "kitchen_order_status_history",
    }
)

_ROUTE_UPDATES = (
    ("pos", "/retail", "/modules/pos"),
    ("barcode_management", "/retail", "/modules/barcode"),
    ("wholesale_pricing", "/retail", "/modules/wholesale"),
    ("digital_menu", "/restaurant", "/modules/menu"),
    ("table_management", "/restaurant", "/modules/tables"),
    ("restaurant_orders", "/restaurant", "/modules/restaurant-orders"),
    ("kitchen_display", "/restaurant", "/modules/kds"),
    ("recipe_management", "/restaurant", "/modules/recipes"),
    ("restaurant_billing", "/restaurant", "/modules/restaurant-billing"),
    ("student_management", "/education", "/modules/students"),
    ("education_attendance", "/education", "/modules/edu-attendance"),
    ("timetable", "/education", "/modules/timetable"),
    ("examination", "/education", "/modules/examinations"),
    ("school_fees", "/education", "/modules/school-fees"),
    ("patient_management", "/healthcare", "/modules/patients"),
    ("appointments", "/healthcare", "/modules/appointments"),
    ("doctor_management", "/healthcare", "/modules/doctors"),
    ("medical_records", "/healthcare", "/modules/medical-records"),
    ("laboratory_management", "/healthcare", "/modules/lab"),
    ("bill_of_materials", "/manufacturing", "/modules/bom"),
    ("work_orders", "/manufacturing", "/modules/work-orders"),
    ("quality_control", "/manufacturing", "/modules/qc"),
    ("construction_projects", "/construction", "/modules/construction-projects"),
    ("site_management", "/construction", "/modules/sites"),
    ("project_expenses", "/construction", "/modules/project-expenses"),
    ("room_management", "/hotel", "/modules/rooms"),
    ("reservations", "/hotel", "/modules/reservations"),
    ("housekeeping", "/hotel", "/modules/housekeeping"),
    ("fleet_management", "/transport", "/modules/fleet"),
    ("vehicle_management", "/transport", "/modules/vehicles"),
    ("driver_management", "/transport", "/modules/drivers"),
    ("trip_management", "/transport", "/modules/trips"),
    ("fuel_management", "/transport", "/modules/fuel"),
    ("farm_management", "/agriculture", "/modules/farms"),
    ("crop_management", "/agriculture", "/modules/crops"),
    ("harvest_records", "/agriculture", "/modules/harvests"),
    ("it_projects", "/consultancy", "/modules/it-projects"),
    ("timesheets", "/consultancy", "/modules/timesheets"),
    ("service_tickets", "/consultancy", "/modules/tickets"),
    ("service_billing", "/consultancy", "/modules/service-billing"),
)


def upgrade() -> None:
    all_names: list[str] = []
    for model in _ORDERED_MODELS:
        tbl = model.__table__
        all_names.append(tbl.name)
        op.execute(CreateTable(tbl))
        # Ensure tenant_id index exists
        for col in tbl.columns:
            if col.index and col.name != "id":
                op.create_index(f"ix_{tbl.name}_{col.name}", tbl.name, [col.name])

    # Grants for least-privilege runtime role erp_app
    table_csv = ", ".join(all_names)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table_csv} TO erp_app;
            END IF;
        END
        $$;
        """
    )

    # ENABLE + FORCE ROW LEVEL SECURITY on every Phase 7 table
    for name in all_names:
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"CREATE POLICY {name}_select_policy ON {name} FOR SELECT "
            "USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )
        op.execute(
            f"CREATE POLICY {name}_insert_policy ON {name} FOR INSERT "
            "WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
        )
        if name in _APPEND_ONLY_TABLES:
            op.execute(
                f"CREATE POLICY {name}_no_update_policy ON {name} FOR UPDATE "
                "USING (false) WITH CHECK (false);"
            )
            op.execute(
                f"CREATE POLICY {name}_no_delete_policy ON {name} FOR DELETE USING (false);"
            )
        else:
            op.execute(
                f"CREATE POLICY {name}_update_policy ON {name} FOR UPDATE "
                "USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin()) "
                "WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
            )
            op.execute(
                f"CREATE POLICY {name}_delete_policy ON {name} FOR DELETE "
                "USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());"
            )

    # Update Phase 4 module registry routes to live Phase 7 Next.js pages
    for mk, new_route, _ in _ROUTE_UPDATES:
        op.execute(
            sa.text("UPDATE module_registry SET route_path = :r WHERE module_key = :k").bindparams(
                r=new_route, k=mk
            )
        )


def downgrade() -> None:
    for mk, _, old_route in _ROUTE_UPDATES:
        op.execute(
            sa.text("UPDATE module_registry SET route_path = :r WHERE module_key = :k").bindparams(
                r=old_route, k=mk
            )
        )

    for model in reversed(_ORDERED_MODELS):
        name = model.__table__.name
        for suffix in (
            "select_policy",
            "insert_policy",
            "update_policy",
            "delete_policy",
            "no_update_policy",
            "no_delete_policy",
        ):
            op.execute(f"DROP POLICY IF EXISTS {name}_{suffix} ON {name};")
        op.drop_table(name)
