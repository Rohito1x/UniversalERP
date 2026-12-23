"""Phase 8 HR Management, Payroll & Workforce Management.

Revision ID: 0008_hr_payroll_workforce
Revises: 0007_industry_erp_modules
Create Date: 2026-12-23 07:45:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import CreateTable

from app.hr import models as _hr_m
from app.payroll import models as _pay_m

revision: str = "0008_hr_payroll_workforce"
down_revision: str | Sequence[str] | None = "0007_industry_erp_modules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORDERED_MODELS = (
    # 8A Org & Employees
    _hr_m.HrSettings,
    _hr_m.Department,
    _hr_m.Designation,
    _hr_m.Employee,
    _hr_m.EmployeeProfile,
    _hr_m.EmployeeContact,
    _hr_m.EmployeeEmploymentHistory,
    _hr_m.EmployeeSalaryHistory,
    _hr_m.EmployeeDocument,
    # 8B Shifts & Attendance
    _hr_m.EmployeeShift,
    _hr_m.ShiftAssignment,
    _hr_m.HolidayCalendar,
    _hr_m.HrAttendanceRecord,
    _hr_m.AttendanceCorrection,
    # 8C Leave
    _hr_m.LeaveType,
    _hr_m.LeavePolicy,
    _hr_m.LeaveBalance,
    _hr_m.LeaveApplication,
    _hr_m.LeaveApproval,
    # 8E HR Requests & Announcements
    _hr_m.HrRequest,
    _hr_m.HrApproval,
    _hr_m.CompanyAnnouncement,
    # 8F Performance & Recruitment
    _hr_m.PerformanceCycle,
    _hr_m.EmployeeGoal,
    _hr_m.PerformanceReview,
    _hr_m.JobPosition,
    _hr_m.JobApplication,
    _hr_m.Interview,
    _hr_m.OnboardingTask,
    # Notifications & Audit
    _hr_m.InAppNotification,
    _hr_m.HrAuditLog,
    # 8D Payroll
    _pay_m.PayrollTaxRule,
    _pay_m.PayrollPeriod,
    _pay_m.SalaryStructure,
    _pay_m.SalaryComponent,
    _pay_m.EmployeeSalaryStructure,
    _pay_m.PayrollRun,
    _pay_m.PayrollItem,
    _pay_m.PayrollEarning,
    _pay_m.PayrollDeduction,
    _pay_m.EmployeeLoan,
    _pay_m.SalaryAdvance,
    _pay_m.EmployeePayslip,
)

_APPEND_ONLY_TABLES = frozenset({"hr_audit_logs"})

_ROUTE_UPDATES = (
    ("employees", "/hr", "/modules/employees"),
    ("payroll", "/payroll", "/modules/payroll"),
)


def upgrade() -> None:
    all_names: list[str] = []
    for model in _ORDERED_MODELS:
        tbl = model.__table__
        all_names.append(tbl.name)
        op.execute(CreateTable(tbl))
        for col in tbl.columns:
            if col.index and col.name != "id":
                op.create_index(f"ix_{tbl.name}_{col.name}", tbl.name, [col.name])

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
