"""Phase 3 business registration, onboarding, document management, verification, and RLS.

Revision ID: 0003_business_onboarding
Revises: 0002_auth_and_multitenancy_rls
Create Date: 2026-12-22 17:45:00+00:00
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_business_onboarding"
down_revision: str | Sequence[str] | None = "0002_auth_and_multitenancy_rls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_TABLES = (
    "business_profiles",
    "business_tax_profiles",
    "business_logos",
    "business_documents",
    "business_onboarding_applications",
    "business_verification_history",
    "business_settings",
    "outbox_events",
)


def _ns_uuid(key: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_DNS, f"universal-erp.seed.{key}")


def _seed_reference_data() -> None:
    conn = op.get_bind()

    countries = [
        {
            "id": _ns_uuid("country.NP"),
            "iso_code": "NP",
            "name": "Nepal",
            "currency_code": "NPR",
            "default_timezone": "Asia/Kathmandu",
            "tax_schema": {
                "supports_pan": True,
                "supports_vat": True,
                "vat_optional_unless_registered": True,
                "primary_label": "PAN Number",
                "secondary_label": "VAT Registration Number",
                "default_fiscal_year": "2083/84",
            },
        },
        {
            "id": _ns_uuid("country.IN"),
            "iso_code": "IN",
            "name": "India",
            "currency_code": "INR",
            "default_timezone": "Asia/Kolkata",
            "tax_schema": {
                "supports_pan": True,
                "supports_vat": False,
                "primary_label": "PAN",
                "secondary_label": "GSTIN",
                "default_fiscal_year": "2026-27",
            },
        },
        {
            "id": _ns_uuid("country.US"),
            "iso_code": "US",
            "name": "United States",
            "currency_code": "USD",
            "default_timezone": "America/New_York",
            "tax_schema": {
                "supports_pan": False,
                "supports_vat": False,
                "primary_label": "EIN",
                "secondary_label": "State Tax ID",
                "default_fiscal_year": "2026",
            },
        },
        {
            "id": _ns_uuid("country.GB"),
            "iso_code": "GB",
            "name": "United Kingdom",
            "currency_code": "GBP",
            "default_timezone": "Europe/London",
            "tax_schema": {
                "supports_pan": False,
                "supports_vat": True,
                "vat_optional_unless_registered": True,
                "primary_label": "Company Registration Number",
                "secondary_label": "VAT Number",
                "default_fiscal_year": "2026-27",
            },
        },
    ]

    for c in countries:
        conn.execute(
            sa.text(
                """
                INSERT INTO countries (id, iso_code, name, currency_code, default_timezone, tax_schema, is_active)
                VALUES (:id, :iso_code, :name, :currency_code, :default_timezone, CAST(:tax_schema AS jsonb), true)
                ON CONFLICT (iso_code) DO NOTHING
                """
            ),
            {**c, "tax_schema": json.dumps(c["tax_schema"])},
        )

    np_id = _ns_uuid("country.NP")
    nepal_geo = [
        ("NP-P1", "Koshi Province", {"Morang": ["Biratnagar Metropolitan City"], "Jhapa": ["Birtamod Municipality"], "Sunsari": ["Dharan Sub-Metropolitan City", "Itahari Sub-Metropolitan City"]}),
        ("NP-P2", "Madhesh Province", {"Dhanusha": ["Janakpurdham Sub-Metropolitan City"], "Parsa": ["Birgunj Metropolitan City"]}),
        ("NP-P3", "Bagmati Province", {"Kathmandu": ["Kathmandu Metropolitan City", "Budhanilkantha Municipality"], "Lalitpur": ["Lalitpur Metropolitan City"], "Bhaktapur": ["Bhaktapur Municipality"], "Chitwan": ["Bharatpur Metropolitan City"]}),
        ("NP-P4", "Gandaki Province", {"Kaski": ["Pokhara Metropolitan City"]}),
        ("NP-P5", "Lumbini Province", {"Rupandehi": ["Butwal Sub-Metropolitan City", "Siddharthanagar Municipality"], "Banke": ["Nepalgunj Sub-Metropolitan City"]}),
        ("NP-P6", "Karnali Province", {"Surkhet": ["Birendranagar Municipality"]}),
        ("NP-P7", "Sudurpashchim Province", {"Kailali": ["Dhangadhi Sub-Metropolitan City"]}),
    ]

    for prov_code, prov_name, districts_map in nepal_geo:
        prov_id = _ns_uuid(f"province.{prov_code}")
        conn.execute(
            sa.text(
                """
                INSERT INTO provinces (id, country_id, code, name)
                VALUES (:id, :country_id, :code, :name)
                ON CONFLICT (country_id, code) DO NOTHING
                """
            ),
            {"id": prov_id, "country_id": np_id, "code": prov_code, "name": prov_name},
        )
        for dist_name, munis in districts_map.items():
            dist_id = _ns_uuid(f"district.{prov_code}.{dist_name}")
            conn.execute(
                sa.text(
                    """
                    INSERT INTO districts (id, province_id, name)
                    VALUES (:id, :province_id, :name)
                    ON CONFLICT (province_id, name) DO NOTHING
                    """
                ),
                {"id": dist_id, "province_id": prov_id, "name": dist_name},
            )
            for muni_name in munis:
                muni_type = (
                    "metropolitan"
                    if "Metropolitan City" in muni_name and "Sub-" not in muni_name
                    else "sub_metropolitan"
                    if "Sub-Metropolitan" in muni_name
                    else "municipality"
                )
                conn.execute(
                    sa.text(
                        """
                        INSERT INTO municipalities (id, district_id, name, municipality_type)
                        VALUES (:id, :district_id, :name, :muni_type)
                        ON CONFLICT (district_id, name) DO NOTHING
                        """
                    ),
                    {
                        "id": _ns_uuid(f"muni.{dist_name}.{muni_name}"),
                        "district_id": dist_id,
                        "name": muni_name,
                        "muni_type": muni_type,
                    },
                )

    industries = [
        ("retail_wholesale", "Retail & Wholesale", "Shops, supermarkets, distributors, and trading firms", ["sales", "pos", "inventory", "crm", "invoicing", "accounting"]),
        ("restaurant_cafe", "Restaurant & Cafe", "Restaurants, cafes, bakeries, and food service", ["restaurant", "pos", "inventory", "sales", "invoicing", "accounting"]),
        ("education_school", "Education & School", "Schools, colleges, academies, and institutes", ["education", "invoicing", "accounting", "hr"]),
        ("healthcare_clinic", "Healthcare & Clinic", "Clinics, hospitals, diagnostics, and pharmacies", ["healthcare", "inventory", "invoicing", "accounting", "hr"]),
        ("manufacturing", "Manufacturing", "Factories, workshops, and production units", ["manufacturing", "inventory", "purchases", "sales", "accounting"]),
        ("construction", "Construction", "Contractors, builders, and civil engineering firms", ["construction", "inventory", "purchases", "expenses", "accounting"]),
        ("hotel_hospitality", "Hotel & Hospitality", "Hotels, resorts, lodges, and guest houses", ["hospitality", "restaurant", "invoicing", "accounting", "hr"]),
        ("transportation_logistics", "Transportation & Logistics", "Freight, fleet, courier, and delivery businesses", ["logistics", "expenses", "invoicing", "accounting", "hr"]),
        ("agriculture", "Agriculture", "Farms, agribusinesses, and cooperative producers", ["agriculture", "inventory", "sales", "expenses", "accounting"]),
        ("it_consultancy", "IT & Consultancy", "Software firms, agencies, and professional services", ["consultancy", "crm", "invoicing", "accounting", "hr", "payroll"]),
    ]

    for slug, name, desc, default_modules in industries:
        conn.execute(
            sa.text(
                """
                INSERT INTO industries (id, slug, name, description, default_modules, is_active)
                VALUES (:id, :slug, :name, :description, CAST(:default_modules AS jsonb), true)
                ON CONFLICT (slug) DO NOTHING
                """
            ),
            {
                "id": _ns_uuid(f"industry.{slug}"),
                "slug": slug,
                "name": name,
                "description": desc,
                "default_modules": json.dumps(default_modules),
            },
        )

    # Dynamic Nepal document requirements (configurable by admins later)
    reqs = [
        ("NP", None, None, "business_registration_certificate", "Business Registration Certificate", True, {"require_document_number": True}),
        ("NP", None, None, "pan_certificate", "PAN Registration Certificate", True, {"require_document_number": True}),
        ("NP", None, None, "vat_certificate", "VAT Registration Certificate", False, {"conditional_field": "is_vat_registered"}),
        ("NP", None, None, "local_government_registration", "Local Government / Ward Registration", False, {}),
        ("NP", "healthcare_clinic", None, "industry_license", "Health Facility / Clinic Operating License", True, {"require_expiry_date": True}),
        ("NP", "education_school", None, "industry_license", "Educational Institution Operating Permit", True, {}),
        ("NP", "manufacturing", None, "industry_license", "Industry Registration / Department License", True, {}),
        ("IN", None, None, "business_registration_certificate", "Certificate of Incorporation / Registration", True, {}),
        ("US", None, None, "business_registration_certificate", "Certificate of Formation / EIN Letter", True, {}),
        ("GB", None, None, "business_registration_certificate", "Companies House Certificate of Incorporation", True, {}),
    ]
    for iso, ind_slug, btype, doc_type, display, required, rules in reqs:
        conn.execute(
            sa.text(
                """
                INSERT INTO business_document_requirements
                    (id, country_id, industry_id, business_type, document_type, display_name, is_required, validity_rules, is_active)
                VALUES
                    (:id, :country_id, :industry_id, :business_type, :document_type, :display_name, :is_required, CAST(:validity_rules AS jsonb), true)
                ON CONFLICT (id) DO NOTHING
                """
            ),
            {
                "id": _ns_uuid(f"docreq.{iso}.{ind_slug or 'all'}.{btype or 'all'}.{doc_type}"),
                "country_id": _ns_uuid(f"country.{iso}"),
                "industry_id": _ns_uuid(f"industry.{ind_slug}") if ind_slug else None,
                "business_type": btype,
                "document_type": doc_type,
                "display_name": display,
                "is_required": required,
                "validity_rules": json.dumps(rules),
            },
        )


def upgrade() -> None:
    # 1. Platform admin flag on users (cannot be set by public registration/profile update)
    op.add_column(
        "users",
        sa.Column("is_platform_admin", sa.Boolean(), server_default="false", nullable=False),
    )

    # 2. Verified transaction-local admin check (even setting GUC cannot elevate non-admins!)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_is_platform_admin()
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public
        AS $$
            SELECT COALESCE(
                current_setting('app.current_admin_mode', true) = 'on'
                AND EXISTS (
                    SELECT 1 FROM users u
                    WHERE u.id = app_current_user_id()
                      AND u.is_platform_admin = true
                      AND u.is_active = true
                      AND u.is_suspended = false
                ),
                false
            );
        $$;
        """
    )

    # 3. Global reference catalog tables
    op.create_table(
        "countries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("iso_code", sa.String(length=2), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("currency_code", sa.String(length=3), nullable=False),
        sa.Column("default_timezone", sa.String(length=64), nullable=False),
        sa.Column("tax_schema", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_countries"),
        sa.UniqueConstraint("iso_code", name="uq_countries_iso_code"),
    )
    op.create_index("ix_countries_iso_code", "countries", ["iso_code"], unique=True)

    op.create_table(
        "provinces",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("country_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.ForeignKeyConstraint(["country_id"], ["countries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_provinces"),
        sa.UniqueConstraint("country_id", "code", name="uq_provinces_country_code"),
    )
    op.create_index("ix_provinces_country_id", "provinces", ["country_id"])

    op.create_table(
        "districts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("province_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.ForeignKeyConstraint(["province_id"], ["provinces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_districts"),
        sa.UniqueConstraint("province_id", "name", name="uq_districts_province_name"),
    )
    op.create_index("ix_districts_province_id", "districts", ["province_id"])

    op.create_table(
        "municipalities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("district_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("municipality_type", sa.String(length=40), server_default="municipality", nullable=False),
        sa.ForeignKeyConstraint(["district_id"], ["districts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_municipalities"),
        sa.UniqueConstraint("district_id", "name", name="uq_municipalities_district_name"),
    )
    op.create_index("ix_municipalities_district_id", "municipalities", ["district_id"])

    op.create_table(
        "industries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("default_modules", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_industries"),
        sa.UniqueConstraint("slug", name="uq_industries_slug"),
    )
    op.create_index("ix_industries_slug", "industries", ["slug"], unique=True)

    op.create_table(
        "business_document_requirements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("country_id", sa.Uuid(), nullable=False),
        sa.Column("industry_id", sa.Uuid(), nullable=True),
        sa.Column("business_type", sa.String(length=64), nullable=True),
        sa.Column("document_type", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("is_required", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("validity_rules", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["country_id"], ["countries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["industry_id"], ["industries.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_business_document_requirements"),
    )
    op.create_index("ix_business_document_requirements_country_id", "business_document_requirements", ["country_id"])
    op.create_index("ix_business_document_requirements_industry_id", "business_document_requirements", ["industry_id"])
    op.create_index("ix_doc_req_lookup", "business_document_requirements", ["country_id", "industry_id", "business_type", "is_active"])

    # 4. Tenant-owned business onboarding tables
    op.create_table(
        "business_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("legal_name", sa.String(length=250), nullable=False),
        sa.Column("trading_name", sa.String(length=250), nullable=True),
        sa.Column("registration_number", sa.String(length=120), nullable=True),
        sa.Column("business_type", sa.String(length=64), nullable=False),
        sa.Column("country_id", sa.Uuid(), nullable=False),
        sa.Column("province_id", sa.Uuid(), nullable=True),
        sa.Column("district_id", sa.Uuid(), nullable=True),
        sa.Column("municipality_id", sa.Uuid(), nullable=True),
        sa.Column("ward_number", sa.String(length=20), nullable=True),
        sa.Column("street_address", sa.String(length=300), nullable=True),
        sa.Column("postal_code", sa.String(length=32), nullable=True),
        sa.Column("business_phone", sa.String(length=40), nullable=True),
        sa.Column("business_email", sa.String(length=320), nullable=True),
        sa.Column("website", sa.String(length=300), nullable=True),
        sa.Column("establishment_date", sa.Date(), nullable=True),
        sa.Column("employee_count", sa.Integer(), nullable=True),
        sa.Column("branch_count", sa.Integer(), nullable=True),
        sa.Column("industry_information", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["country_id"], ["countries.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["province_id"], ["provinces.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["district_id"], ["districts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["municipality_id"], ["municipalities.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_business_profiles"),
        sa.UniqueConstraint("tenant_id", name="uq_business_profiles_tenant_id"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_business_profiles_tenant_id_id"),
    )
    op.create_index("ix_business_profiles_tenant_id", "business_profiles", ["tenant_id"])
    op.create_index("ix_business_profiles_country_id", "business_profiles", ["country_id"])

    op.create_table(
        "business_tax_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("country_id", sa.Uuid(), nullable=False),
        sa.Column("tax_identifier_type", sa.String(length=64), nullable=True),
        sa.Column("pan_number", sa.String(length=64), nullable=True),
        sa.Column("vat_number", sa.String(length=64), nullable=True),
        sa.Column("is_vat_registered", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("registration_status", sa.String(length=40), server_default="unverified", nullable=False),
        sa.Column("tax_configuration", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["country_id"], ["countries.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_business_tax_profiles"),
        sa.UniqueConstraint("tenant_id", name="uq_business_tax_profiles_tenant_id"),
    )
    op.create_index("ix_business_tax_profiles_tenant_id", "business_tax_profiles", ["tenant_id"])
    op.create_index("ix_business_tax_profiles_country_id", "business_tax_profiles", ["country_id"])

    op.create_table(
        "business_logos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("mime_type", sa.String(length=64), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("scan_status", sa.String(length=24), server_default="clean", nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.CheckConstraint("scan_status IN ('pending', 'clean', 'rejected')", name="ck_business_logos_scan_status"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_business_logos"),
        sa.UniqueConstraint("storage_key", name="uq_business_logos_storage_key"),
    )
    op.create_index("ix_business_logos_tenant_id", "business_logos", ["tenant_id"])
    op.create_index(
        "ix_business_logos_one_active_per_tenant",
        "business_logos",
        ["tenant_id"],
        unique=True,
        postgresql_where=sa.text("is_active = true"),
    )

    op.create_table(
        "business_documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("document_type", sa.String(length=64), nullable=False),
        sa.Column("document_number", sa.String(length=120), nullable=True),
        sa.Column("issuing_authority", sa.String(length=200), nullable=True),
        sa.Column("issue_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=64), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("scan_status", sa.String(length=24), server_default="clean", nullable=False),
        sa.Column("verification_status", sa.String(length=40), server_default="pending", nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("replaces_document_id", sa.Uuid(), nullable=True),
        sa.Column("is_current", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "verification_status IN ('pending', 'under_review', 'approved', 'rejected', 'expired', 'additional_information_required')",
            name="ck_business_documents_verification_status_valid",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["replaces_document_id"], ["business_documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_business_documents"),
        sa.UniqueConstraint("storage_key", name="uq_business_documents_storage_key"),
    )
    op.create_index("ix_business_documents_tenant_id", "business_documents", ["tenant_id"])
    op.create_index("ix_business_documents_tenant_type_curr", "business_documents", ["tenant_id", "document_type", "is_current"])

    op.create_table(
        "business_onboarding_applications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("application_status", sa.String(length=40), server_default="draft", nullable=False),
        sa.Column("current_step", sa.Integer(), server_default="1", nullable=False),
        sa.Column("owner_information", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("internal_notes", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "application_status IN ('draft', 'submitted', 'under_review', 'additional_information_required', 'approved', 'rejected', 'suspended')",
            name="ck_business_onboarding_applications_application_status_valid",
        ),
        sa.CheckConstraint("current_step >= 1 AND current_step <= 7", name="ck_business_onboarding_applications_current_step_range"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_business_onboarding_applications"),
        sa.UniqueConstraint("tenant_id", name="uq_onboarding_apps_tenant_id"),
    )
    op.create_index("ix_business_onboarding_applications_tenant_id", "business_onboarding_applications", ["tenant_id"])
    op.create_index("ix_business_onboarding_applications_owner_user_id", "business_onboarding_applications", ["owner_user_id"])
    op.create_index("ix_onboarding_apps_status_submitted", "business_onboarding_applications", ["application_status", "submitted_at"])

    op.create_table(
        "business_verification_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("application_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", sa.String(length=40), nullable=True),
        sa.Column("new_status", sa.String(length=40), nullable=False),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("comments", sa.Text(), nullable=True),
        sa.Column("performed_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["application_id"], ["business_onboarding_applications.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["performed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_business_verification_history"),
    )
    op.create_index("ix_business_verification_history_tenant_id", "business_verification_history", ["tenant_id"])
    op.create_index("ix_verif_hist_app_created", "business_verification_history", ["application_id", "created_at"])

    op.create_table(
        "business_settings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="NPR", nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default="Asia/Kathmandu", nullable=False),
        sa.Column("fiscal_year", sa.String(length=40), nullable=True),
        sa.Column("language", sa.String(length=16), server_default="en", nullable=False),
        sa.Column("invoice_prefix", sa.String(length=24), server_default="INV", nullable=False),
        sa.Column("invoice_numbering_preferences", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("default_tax_configuration", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("default_payment_methods", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("working_hours", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("branch_configuration", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_business_settings"),
        sa.UniqueConstraint("tenant_id", name="uq_business_settings_tenant_id"),
    )
    op.create_index("ix_business_settings_tenant_id", "business_settings", ["tenant_id"])

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("payload", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('pending', 'processed', 'failed')", name="ck_outbox_events_status_valid"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_outbox_events"),
    )
    op.create_index("ix_outbox_events_tenant_id", "outbox_events", ["tenant_id"])
    op.create_index("ix_outbox_events_status_created", "outbox_events", ["status", "created_at"])

    # 5. Seed reference data
    _seed_reference_data()

    # 6. Grants for erp_app (read-only on geo/industry; read/write on tenant tables & reqs)
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app') THEN
                GRANT SELECT ON TABLE countries, provinces, districts, municipalities, industries TO erp_app;
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
                    business_document_requirements,
                    business_profiles, business_tax_profiles, business_logos,
                    business_documents, business_onboarding_applications,
                    business_verification_history, business_settings, outbox_events
                TO erp_app;
            END IF;
        END
        $$;
        """
    )

    # 7. Extend existing RLS policies to permit verified app_is_platform_admin()
    op.execute("DROP POLICY IF EXISTS tenants_select_policy ON tenants;")
    op.execute("DROP POLICY IF EXISTS tenants_update_policy ON tenants;")
    op.execute(
        """
        CREATE POLICY tenants_select_policy ON tenants FOR SELECT
            USING (
                id = app_current_tenant_id()
                OR app_is_platform_admin()
                OR EXISTS (
                    SELECT 1 FROM tenant_users tu
                    WHERE tu.tenant_id = tenants.id AND tu.user_id = app_current_user_id()
                )
            );
        """
    )
    op.execute(
        """
        CREATE POLICY tenants_update_policy ON tenants FOR UPDATE
            USING (id = app_current_tenant_id() OR app_is_platform_admin())
            WITH CHECK (id = app_current_tenant_id() OR app_is_platform_admin());
        """
    )

    op.execute("DROP POLICY IF EXISTS tenant_users_select_policy ON tenant_users;")
    op.execute("DROP POLICY IF EXISTS tenant_users_update_policy ON tenant_users;")
    op.execute(
        """
        CREATE POLICY tenant_users_select_policy ON tenant_users FOR SELECT
            USING (
                tenant_id = app_current_tenant_id()
                OR user_id = app_current_user_id()
                OR app_is_platform_admin()
            );
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_users_update_policy ON tenant_users FOR UPDATE
            USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin())
            WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());
        """
    )

    op.execute("DROP POLICY IF EXISTS tenant_audit_events_select_policy ON tenant_audit_events;")
    op.execute("DROP POLICY IF EXISTS tenant_audit_events_insert_policy ON tenant_audit_events;")
    op.execute(
        """
        CREATE POLICY tenant_audit_events_select_policy ON tenant_audit_events FOR SELECT
            USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_audit_events_insert_policy ON tenant_audit_events FOR INSERT
            WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());
        """
    )

    # 8. ENABLE + FORCE ROW LEVEL SECURITY on every new tenant-owned table
    for table in _TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {table}_select_policy ON {table} FOR SELECT
                USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());
            """
        )
        op.execute(
            f"""
            CREATE POLICY {table}_insert_policy ON {table} FOR INSERT
                WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());
            """
        )
        op.execute(
            f"""
            CREATE POLICY {table}_update_policy ON {table} FOR UPDATE
                USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin())
                WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());
            """
        )
        op.execute(
            f"""
            CREATE POLICY {table}_delete_policy ON {table} FOR DELETE
                USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());
            """
        )


def downgrade() -> None:
    for table in _TENANT_TABLES:
        for action in ("select", "insert", "update", "delete"):
            op.execute(f"DROP POLICY IF EXISTS {table}_{action}_policy ON {table};")

    for table in reversed(_TENANT_TABLES):
        op.drop_table(table)

    op.drop_table("business_document_requirements")
    op.drop_table("industries")
    op.drop_table("municipalities")
    op.drop_table("districts")
    op.drop_table("provinces")
    op.drop_table("countries")

    # Restore Phase 2 policies before dropping app_is_platform_admin()
    op.execute("DROP POLICY IF EXISTS tenants_select_policy ON tenants;")
    op.execute("DROP POLICY IF EXISTS tenants_update_policy ON tenants;")
    op.execute(
        """
        CREATE POLICY tenants_select_policy ON tenants FOR SELECT
            USING (
                id = app_current_tenant_id()
                OR EXISTS (
                    SELECT 1 FROM tenant_users tu
                    WHERE tu.tenant_id = tenants.id AND tu.user_id = app_current_user_id()
                )
            );
        """
    )
    op.execute(
        """
        CREATE POLICY tenants_update_policy ON tenants FOR UPDATE
            USING (id = app_current_tenant_id())
            WITH CHECK (id = app_current_tenant_id());
        """
    )
    op.execute("DROP POLICY IF EXISTS tenant_users_select_policy ON tenant_users;")
    op.execute("DROP POLICY IF EXISTS tenant_users_update_policy ON tenant_users;")
    op.execute(
        """
        CREATE POLICY tenant_users_select_policy ON tenant_users FOR SELECT
            USING (tenant_id = app_current_tenant_id() OR user_id = app_current_user_id());
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_users_update_policy ON tenant_users FOR UPDATE
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id());
        """
    )
    op.execute("DROP POLICY IF EXISTS tenant_audit_events_select_policy ON tenant_audit_events;")
    op.execute("DROP POLICY IF EXISTS tenant_audit_events_insert_policy ON tenant_audit_events;")
    op.execute(
        """
        CREATE POLICY tenant_audit_events_select_policy ON tenant_audit_events FOR SELECT
            USING (tenant_id = app_current_tenant_id());
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_audit_events_insert_policy ON tenant_audit_events FOR INSERT
            WITH CHECK (tenant_id = app_current_tenant_id());
        """
    )

    op.execute("DROP FUNCTION IF EXISTS app_is_platform_admin();")
    op.drop_column("users", "is_platform_admin")
