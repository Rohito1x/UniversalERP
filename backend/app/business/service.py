"""Business onboarding draft management, dynamic requirements, logo & document services."""

from __future__ import annotations

import contextlib
import re
import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_tenant_event
from app.auth.models import User
from app.business.file_security import (
    CropRegion,
    MalwareScanner,
    validate_and_sanitize_document,
    validate_and_sanitize_logo,
)
from app.business.models import (
    BusinessDocument,
    BusinessDocumentRequirement,
    BusinessLogo,
    BusinessOnboardingApplication,
    BusinessProfile,
    BusinessSettings,
    BusinessTaxProfile,
    BusinessVerificationHistory,
    Country,
    District,
    Industry,
    Municipality,
    Province,
)
from app.business.schemas import (
    CONFIGURABLE_BUSINESS_TYPES,
    BusinessProfileOut,
    BusinessSettingsOut,
    BusinessTaxProfileOut,
    CountryOut,
    CreateApplicationRequest,
    DistrictOut,
    DocumentRequirementOut,
    DocumentResponse,
    IndustryOut,
    LogoResponse,
    MunicipalityOut,
    OnboardingApplicationResponse,
    OnboardingStatusResponse,
    ProvinceOut,
    ReferenceDataResponse,
    UpdateApplicationDraftRequest,
    VerificationHistoryOut,
)
from app.business.storage import (
    ObjectStorageBackend,
    assert_key_belongs_to_tenant,
    build_document_storage_key,
    build_logo_storage_key,
    get_object_storage,
)
from app.core.exceptions import AppError
from app.database.tenant_context import set_tenant_context, set_user_context
from app.taxation.adapters import get_compliance_adapter
from app.tenants.models import Tenant, TenantUser

EDITABLE_STATUSES = ("draft", "additional_information_required", "rejected")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _slugify(name: str) -> str:
    base = _SLUG_RE.sub("-", name.strip().lower()).strip("-")[:80] or "business"
    return f"{base}-{uuid.uuid4().hex[:8]}"


def _to_logo_response(
    logo: BusinessLogo | None, *, admin_app_id: uuid.UUID | None = None
) -> LogoResponse | None:
    if logo is None:
        return None
    preview_url = (
        f"/api/v1/admin/onboarding/applications/{admin_app_id}/logo"
        if admin_app_id is not None
        else "/api/v1/onboarding/logo/content"
    )
    return LogoResponse(
        id=logo.id,
        mime_type=logo.mime_type,
        file_size=logo.file_size,
        width=logo.width,
        height=logo.height,
        sha256_hex=logo.sha256_hex,
        scan_status=logo.scan_status,
        uploaded_at=logo.uploaded_at,
        is_active=logo.is_active,
        preview_url=preview_url,
    )


def _to_document_response(doc: BusinessDocument, *, is_admin: bool = False) -> DocumentResponse:
    url = (
        f"/api/v1/admin/onboarding/documents/{doc.id}/content"
        if is_admin
        else f"/api/v1/onboarding/documents/{doc.id}/content"
    )
    return DocumentResponse(
        id=doc.id,
        document_type=doc.document_type,
        document_number=doc.document_number,
        issuing_authority=doc.issuing_authority,
        issue_date=doc.issue_date,
        expiry_date=doc.expiry_date,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        file_size=doc.file_size,
        scan_status=doc.scan_status,
        verification_status=doc.verification_status,
        rejection_reason=doc.rejection_reason,
        replaces_document_id=doc.replaces_document_id,
        is_current=doc.is_current,
        reviewed_at=doc.reviewed_at,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        download_url=url,
    )


def _to_profile_out(profile: BusinessProfile | None) -> BusinessProfileOut | None:
    if profile is None:
        return None
    return BusinessProfileOut(
        id=profile.id,
        legal_name=profile.legal_name,
        trading_name=profile.trading_name,
        registration_number=profile.registration_number,
        business_type=profile.business_type,
        country_id=profile.country_id,
        province_id=profile.province_id,
        district_id=profile.district_id,
        municipality_id=profile.municipality_id,
        ward_number=profile.ward_number,
        street_address=profile.street_address,
        postal_code=profile.postal_code,
        business_phone=profile.business_phone,
        business_email=profile.business_email,
        website=profile.website,
        establishment_date=profile.establishment_date,
        employee_count=profile.employee_count,
        branch_count=profile.branch_count,
        industry_information=profile.industry_information,
    )


def _to_tax_out(tax: BusinessTaxProfile | None) -> BusinessTaxProfileOut | None:
    if tax is None:
        return None
    return BusinessTaxProfileOut(
        id=tax.id,
        country_id=tax.country_id,
        tax_identifier_type=tax.tax_identifier_type,
        pan_number=tax.pan_number,
        vat_number=tax.vat_number,
        is_vat_registered=tax.is_vat_registered,
        registration_status=tax.registration_status,
        tax_configuration=tax.tax_configuration,
    )


def _to_settings_out(settings: BusinessSettings | None) -> BusinessSettingsOut | None:
    if settings is None:
        return None
    return BusinessSettingsOut(
        id=settings.id,
        currency=settings.currency,
        timezone=settings.timezone,
        fiscal_year=settings.fiscal_year,
        language=settings.language,
        invoice_prefix=settings.invoice_prefix,
        invoice_numbering_preferences=settings.invoice_numbering_preferences,
        default_tax_configuration=settings.default_tax_configuration,
        default_payment_methods=settings.default_payment_methods,
        working_hours=settings.working_hours,
        branch_configuration=settings.branch_configuration,
    )


def get_reference_data(session: Session) -> ReferenceDataResponse:
    countries = (
        session.execute(
            select(Country).where(Country.is_active.is_(True)).order_by(Country.name.asc())
        )
        .scalars()
        .all()
    )
    provinces = session.execute(select(Province).order_by(Province.code.asc())).scalars().all()
    districts = session.execute(select(District).order_by(District.name.asc())).scalars().all()
    municipalities = (
        session.execute(select(Municipality).order_by(Municipality.name.asc())).scalars().all()
    )
    industries = (
        session.execute(
            select(Industry).where(Industry.is_active.is_(True)).order_by(Industry.name.asc())
        )
        .scalars()
        .all()
    )
    return ReferenceDataResponse(
        countries=[CountryOut.model_validate(c) for c in countries],
        provinces=[ProvinceOut.model_validate(p) for p in provinces],
        districts=[DistrictOut.model_validate(d) for d in districts],
        municipalities=[MunicipalityOut.model_validate(m) for m in municipalities],
        industries=[IndustryOut.model_validate(i) for i in industries],
        business_types=list(CONFIGURABLE_BUSINESS_TYPES),
    )


def resolve_document_requirements(
    session: Session,
    *,
    country_id: uuid.UUID,
    industry_ids: list[uuid.UUID] | None = None,
    business_type: str | None = None,
) -> list[BusinessDocumentRequirement]:
    all_reqs = (
        session.execute(
            select(BusinessDocumentRequirement).where(
                BusinessDocumentRequirement.country_id == country_id,
                BusinessDocumentRequirement.is_active.is_(True),
            )
        )
        .scalars()
        .all()
    )

    ind_set = set(industry_ids or [])
    matched: list[BusinessDocumentRequirement] = []
    for req in all_reqs:
        if req.industry_id is not None and req.industry_id not in ind_set:
            continue
        if (
            req.business_type is not None
            and business_type is not None
            and req.business_type != business_type
        ):
            continue
        if req.business_type is not None and business_type is None:
            continue
        matched.append(req)
    return matched


def compute_missing_onboarding_items(
    *,
    app_row: BusinessOnboardingApplication,
    profile: BusinessProfile | None,
    tax: BusinessTaxProfile | None,
    logo: BusinessLogo | None,
    current_docs: list[BusinessDocument],
    requirements: list[BusinessDocumentRequirement],
    country: Country | None,
) -> list[str]:
    missing: list[str] = []
    owner_info = app_row.owner_information or {}
    if not owner_info.get("full_name") or not owner_info.get("email"):
        missing.append("Owner information (full name and email) is required.")

    if profile is None or not profile.legal_name.strip():
        missing.append("Business legal name is required.")
    if profile is None or not profile.business_type:
        missing.append("Business type is required.")

    if country is not None and profile is not None:
        adapter = get_compliance_adapter(
            country.iso_code, currency=country.currency_code, timezone=country.default_timezone
        )
        missing.extend(
            adapter.validate_tax_fields(
                business_type=profile.business_type,
                pan_number=tax.pan_number if tax else None,
                vat_number=tax.vat_number if tax else None,
                is_vat_registered=tax.is_vat_registered if tax else False,
            )
        )

    if logo is None or not logo.is_active or logo.scan_status != "clean":
        missing.append("A valid business logo (PNG or JPEG) is mandatory.")

    docs_by_type: dict[str, list[BusinessDocument]] = {}
    for doc in current_docs:
        if doc.is_current and doc.scan_status == "clean":
            docs_by_type.setdefault(doc.document_type, []).append(doc)

    is_vat_reg = bool(tax.is_vat_registered) if tax else False
    for req in requirements:
        cond = (req.validity_rules or {}).get("conditional_field")
        needed = req.is_required or (cond == "is_vat_registered" and is_vat_reg)
        if not needed:
            continue
        matching_docs = docs_by_type.get(req.document_type, [])
        if not matching_docs:
            missing.append(f"Required document missing: {req.display_name}.")
        elif all(d.verification_status in ("rejected", "expired") for d in matching_docs):
            missing.append(f"Required document needs replacement: {req.display_name}.")

    return missing


def _find_owner_application_and_bind(
    session: Session, owner_user_id: uuid.UUID
) -> BusinessOnboardingApplication:
    set_user_context(session, owner_user_id)
    membership_rows = (
        session.execute(
            select(TenantUser)
            .where(
                TenantUser.user_id == owner_user_id,
                TenantUser.membership_role == "owner",
                TenantUser.membership_status == "active",
            )
            .order_by(TenantUser.created_at.desc())
        )
        .scalars()
        .all()
    )

    for m in membership_rows:
        set_tenant_context(session, m.tenant_id)
        app_row = session.execute(
            select(BusinessOnboardingApplication).where(
                BusinessOnboardingApplication.tenant_id == m.tenant_id,
                BusinessOnboardingApplication.owner_user_id == owner_user_id,
            )
        ).scalar_one_or_none()
        if app_row is not None:
            return app_row

    raise AppError(
        code="ONBOARDING_APPLICATION_NOT_FOUND",
        message="No business onboarding application found for your account.",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _extract_industry_ids(profile: BusinessProfile | None) -> list[uuid.UUID]:
    if profile is None:
        return []
    info = profile.industry_information or {}
    ids: list[uuid.UUID] = []
    raw_primary = info.get("primary_industry_id")
    if raw_primary:
        with contextlib.suppress(ValueError):
            ids.append(uuid.UUID(str(raw_primary)))
    for raw in info.get("industry_ids") or []:
        try:
            parsed = uuid.UUID(str(raw))
            if parsed not in ids:
                ids.append(parsed)
        except ValueError:
            continue
    return ids


def assemble_application_response(
    session: Session,
    app_row: BusinessOnboardingApplication,
    *,
    is_admin: bool = False,
) -> OnboardingApplicationResponse:
    tenant = session.get(Tenant, app_row.tenant_id)
    profile = session.execute(
        select(BusinessProfile).where(BusinessProfile.tenant_id == app_row.tenant_id)
    ).scalar_one_or_none()
    tax = session.execute(
        select(BusinessTaxProfile).where(BusinessTaxProfile.tenant_id == app_row.tenant_id)
    ).scalar_one_or_none()
    settings = session.execute(
        select(BusinessSettings).where(BusinessSettings.tenant_id == app_row.tenant_id)
    ).scalar_one_or_none()
    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == app_row.tenant_id,
            BusinessLogo.is_active.is_(True),
        )
    ).scalar_one_or_none()
    docs = list(
        session.execute(
            select(BusinessDocument)
            .where(BusinessDocument.tenant_id == app_row.tenant_id)
            .order_by(BusinessDocument.is_current.desc(), BusinessDocument.created_at.desc())
        )
        .scalars()
        .all()
    )

    country: Country | None = session.get(Country, profile.country_id) if profile else None
    requirements: list[BusinessDocumentRequirement] = []
    if profile is not None:
        requirements = resolve_document_requirements(
            session,
            country_id=profile.country_id,
            industry_ids=_extract_industry_ids(profile),
            business_type=profile.business_type,
        )

    missing = compute_missing_onboarding_items(
        app_row=app_row,
        profile=profile,
        tax=tax,
        logo=logo,
        current_docs=[d for d in docs if d.is_current],
        requirements=requirements,
        country=country,
    )

    return OnboardingApplicationResponse(
        id=app_row.id,
        tenant_id=app_row.tenant_id,
        tenant_status=tenant.status if tenant else "pending",
        owner_user_id=app_row.owner_user_id,
        application_status=app_row.application_status,
        current_step=app_row.current_step,
        owner_information=app_row.owner_information or {},
        business_profile=_to_profile_out(profile),
        tax_profile=_to_tax_out(tax),
        settings=_to_settings_out(settings),
        logo=_to_logo_response(logo, admin_app_id=app_row.id if is_admin else None),
        documents=[_to_document_response(d, is_admin=is_admin) for d in docs],
        requirements=[DocumentRequirementOut.model_validate(r) for r in requirements],
        missing_items=missing,
        submitted_at=app_row.submitted_at,
        reviewed_at=app_row.reviewed_at,
        approved_at=app_row.approved_at,
        rejected_at=app_row.rejected_at,
        activated_at=app_row.activated_at,
        rejection_reason=app_row.rejection_reason,
        created_at=app_row.created_at,
        updated_at=app_row.updated_at,
    )


def create_onboarding_application(
    session: Session,
    *,
    owner: User,
    payload: CreateApplicationRequest,
) -> OnboardingApplicationResponse:
    # Enforce single active draft/onboarding application per owner via /applications/me.
    set_user_context(session, owner.id)
    existing_memberships = (
        session.execute(
            select(TenantUser).where(
                TenantUser.user_id == owner.id,
                TenantUser.membership_role == "owner",
                TenantUser.membership_status == "active",
            )
        )
        .scalars()
        .all()
    )
    for m in existing_memberships:
        set_tenant_context(session, m.tenant_id)
        existing_app = session.execute(
            select(BusinessOnboardingApplication).where(
                BusinessOnboardingApplication.tenant_id == m.tenant_id,
                BusinessOnboardingApplication.owner_user_id == owner.id,
            )
        ).scalar_one_or_none()
        if existing_app is not None:
            raise AppError(
                code="ONBOARDING_APPLICATION_EXISTS",
                message="An onboarding application already exists for your account.",
                status_code=status.HTTP_409_CONFLICT,
            )

    country = session.get(Country, payload.country_id)
    if country is None or not country.is_active:
        raise AppError(
            code="INVALID_COUNTRY", message="Selected country is invalid.", status_code=400
        )

    adapter = get_compliance_adapter(
        country.iso_code, currency=country.currency_code, timezone=country.default_timezone
    )
    defaults = adapter.defaults()

    tenant_id = uuid.uuid4()
    set_tenant_context(session, tenant_id)

    # Tenant starts as 'pending' — NOT active ERP access until verified & approved!
    tenant = Tenant(
        id=tenant_id,
        tenant_name=payload.legal_name.strip(),
        tenant_slug=_slugify(payload.legal_name),
        status="pending",
    )
    session.add(tenant)
    session.flush()

    session.add(
        TenantUser(
            tenant_id=tenant_id,
            user_id=owner.id,
            membership_role="owner",
            membership_status="active",
            joined_at=_utc_now(),
        )
    )

    owner_info: dict[str, Any] = (
        payload.owner_information.model_dump()
        if payload.owner_information is not None
        else {
            "full_name": owner.full_name,
            "email": owner.email,
            "phone": owner.phone,
            "designation": "Owner",
            "contact_address": None,
        }
    )

    ind_info: dict[str, Any] = {
        "primary_industry_id": str(payload.primary_industry_id)
        if payload.primary_industry_id
        else None,
        "industry_ids": [str(payload.primary_industry_id)] if payload.primary_industry_id else [],
    }

    session.add(
        BusinessProfile(
            tenant_id=tenant_id,
            legal_name=payload.legal_name.strip(),
            business_type=payload.business_type.strip(),
            country_id=country.id,
            industry_information=ind_info,
        )
    )
    session.add(
        BusinessTaxProfile(
            tenant_id=tenant_id,
            country_id=country.id,
            tax_identifier_type=defaults.tax_identifier_type,
            is_vat_registered=False,
            registration_status="unverified",
            tax_configuration={},
        )
    )
    session.add(
        BusinessSettings(
            tenant_id=tenant_id,
            currency=defaults.currency,
            timezone=defaults.timezone,
            fiscal_year=defaults.fiscal_year,
            language=defaults.language,
            invoice_prefix="INV",
            default_payment_methods=["cash", "bank_transfer"],
        )
    )

    app_row = BusinessOnboardingApplication(
        tenant_id=tenant_id,
        owner_user_id=owner.id,
        application_status="draft",
        current_step=1,
        owner_information=owner_info,
    )
    session.add(app_row)
    session.flush()

    session.add(
        BusinessVerificationHistory(
            tenant_id=tenant_id,
            application_id=app_row.id,
            previous_status=None,
            new_status="draft",
            action="application.created",
            comments="Initial onboarding draft created.",
            performed_by=owner.id,
        )
    )
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=owner.id,
        action="onboarding.created",
        resource_type="onboarding_application",
        resource_id=str(app_row.id),
    )
    response = assemble_application_response(session, app_row)
    session.commit()
    return response


def get_my_application(session: Session, owner: User) -> OnboardingApplicationResponse:
    app_row = _find_owner_application_and_bind(session, owner.id)
    return assemble_application_response(session, app_row)


def _assert_editable(app_row: BusinessOnboardingApplication) -> None:
    if app_row.application_status not in EDITABLE_STATUSES:
        raise AppError(
            code="APPLICATION_LOCKED",
            message=(
                f"Application cannot be edited while status is '{app_row.application_status}'."
            ),
            status_code=status.HTTP_409_CONFLICT,
        )


def update_my_application_draft(
    session: Session,
    *,
    owner: User,
    payload: UpdateApplicationDraftRequest,
) -> OnboardingApplicationResponse:
    app_row = _find_owner_application_and_bind(session, owner.id)
    _assert_editable(app_row)

    if payload.current_step is not None:
        app_row.current_step = payload.current_step
    if payload.owner_information is not None:
        app_row.owner_information = payload.owner_information.model_dump()

    profile = session.execute(
        select(BusinessProfile).where(BusinessProfile.tenant_id == app_row.tenant_id)
    ).scalar_one_or_none()

    if payload.business_information is not None:
        bi = payload.business_information
        country = session.get(Country, bi.country_id)
        if country is None or not country.is_active:
            raise AppError(
                code="INVALID_COUNTRY", message="Selected country is invalid.", status_code=400
            )
        ind_ids = [str(uid) for uid in bi.industry_ids]
        if bi.primary_industry_id and str(bi.primary_industry_id) not in ind_ids:
            ind_ids.insert(0, str(bi.primary_industry_id))
        industry_info = {
            "primary_industry_id": str(bi.primary_industry_id) if bi.primary_industry_id else None,
            "industry_ids": ind_ids,
            "business_category": bi.business_category,
        }
        if profile is None:
            profile = BusinessProfile(tenant_id=app_row.tenant_id)
            session.add(profile)
        profile.legal_name = bi.legal_name.strip()
        profile.trading_name = bi.trading_name.strip() if bi.trading_name else None
        profile.registration_number = (
            bi.registration_number.strip() if bi.registration_number else None
        )
        profile.business_type = bi.business_type.strip()
        profile.country_id = bi.country_id
        profile.province_id = bi.province_id
        profile.district_id = bi.district_id
        profile.municipality_id = bi.municipality_id
        profile.ward_number = bi.ward_number
        profile.street_address = bi.street_address
        profile.postal_code = bi.postal_code
        profile.business_phone = bi.business_phone
        profile.business_email = str(bi.business_email) if bi.business_email else None
        profile.website = bi.website
        profile.establishment_date = bi.establishment_date
        profile.employee_count = bi.employee_count
        profile.branch_count = bi.branch_count
        profile.industry_information = industry_info

        tenant = session.get(Tenant, app_row.tenant_id)
        if tenant is not None:
            tenant.tenant_name = profile.legal_name

    if payload.tax_information is not None:
        ti = payload.tax_information
        tax = session.execute(
            select(BusinessTaxProfile).where(BusinessTaxProfile.tenant_id == app_row.tenant_id)
        ).scalar_one_or_none()
        target_country_id = profile.country_id if profile else None
        if target_country_id is None:
            raise AppError(
                code="BUSINESS_PROFILE_REQUIRED",
                message="Complete business country before saving tax details.",
                status_code=400,
            )
        if tax is None:
            tax = BusinessTaxProfile(tenant_id=app_row.tenant_id, country_id=target_country_id)
            session.add(tax)
        tax.country_id = target_country_id
        tax.tax_identifier_type = ti.tax_identifier_type
        tax.pan_number = ti.pan_number.strip() if ti.pan_number else None
        tax.vat_number = ti.vat_number.strip() if ti.vat_number else None
        tax.is_vat_registered = ti.is_vat_registered
        tax.tax_configuration = {
            "company_registration_number": ti.company_registration_number,
            "firm_registration_details": ti.firm_registration_details,
            "registration_authority": ti.registration_authority,
            "registration_date": ti.registration_date.isoformat() if ti.registration_date else None,
            "industry_license_details": ti.industry_license_details,
            "additional_identifiers": ti.additional_identifiers,
        }

    if payload.settings is not None:
        si = payload.settings
        biz_settings = session.execute(
            select(BusinessSettings).where(BusinessSettings.tenant_id == app_row.tenant_id)
        ).scalar_one_or_none()
        if biz_settings is None:
            biz_settings = BusinessSettings(tenant_id=app_row.tenant_id)
            session.add(biz_settings)
        biz_settings.currency = si.currency.upper()
        biz_settings.timezone = si.timezone
        biz_settings.fiscal_year = si.fiscal_year
        biz_settings.language = si.language
        biz_settings.invoice_prefix = si.invoice_prefix.strip().upper()
        biz_settings.invoice_numbering_preferences = si.invoice_numbering_preferences
        biz_settings.default_tax_configuration = si.default_tax_configuration
        biz_settings.default_payment_methods = si.default_payment_methods
        biz_settings.working_hours = si.working_hours
        biz_settings.branch_configuration = si.branch_configuration

    session.flush()
    response = assemble_application_response(session, app_row)
    session.commit()
    return response


def upload_business_logo(
    session: Session,
    *,
    owner: User,
    raw_bytes: bytes,
    raw_filename: str | None,
    crop: CropRegion | None = None,
    storage: ObjectStorageBackend | None = None,
    scanner: MalwareScanner | None = None,
) -> LogoResponse:
    app_row = _find_owner_application_and_bind(session, owner.id)
    _assert_editable(app_row)

    sanitized = validate_and_sanitize_logo(
        raw_bytes=raw_bytes, raw_filename=raw_filename, crop=crop, scanner=scanner
    )
    active_storage = storage or get_object_storage()
    key = build_logo_storage_key(app_row.tenant_id, sanitized.extension)
    active_storage.put_object(key=key, data=sanitized.data, content_type=sanitized.mime_type)

    # Deactivate previous active logo (partial unique index enforces <= 1 active per tenant).
    old_logos = (
        session.execute(
            select(BusinessLogo).where(
                BusinessLogo.tenant_id == app_row.tenant_id, BusinessLogo.is_active.is_(True)
            )
        )
        .scalars()
        .all()
    )
    for old in old_logos:
        old.is_active = False
    session.flush()

    logo = BusinessLogo(
        tenant_id=app_row.tenant_id,
        storage_key=key,
        mime_type=sanitized.mime_type,
        file_size=sanitized.file_size,
        width=sanitized.width,
        height=sanitized.height,
        sha256_hex=sanitized.sha256_hex,
        scan_status="clean",
        uploaded_by=owner.id,
        is_active=True,
    )
    session.add(logo)
    session.flush()
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=owner.id,
        action="logo.uploaded",
        resource_type="business_logo",
        resource_id=str(logo.id),
        metadata={"mime_type": logo.mime_type, "width": logo.width, "height": logo.height},
    )
    session.refresh(logo)
    prev_branding_ver: int | None = None
    branding_updated = False
    try:
        from app.business.branding_service import (
            extract_and_upsert_branding_for_logo,
            invalidate_branding_cache,
        )
        from app.business.models import TenantBranding

        with session.begin_nested():
            existing_b = session.execute(
                select(TenantBranding).where(TenantBranding.tenant_id == app_row.tenant_id)
            ).scalar_one_or_none()
            prev_branding_ver = existing_b.version if existing_b is not None else None
            extract_and_upsert_branding_for_logo(
                session,
                tenant_id=app_row.tenant_id,
                logo=logo,
                logo_bytes=sanitized.data,
                actor_user_id=owner.id,
                force_auto=False,
            )
        branding_updated = True
    except Exception:
        # Savepoint rollback keeps the enclosing logo upload transaction clean.
        branding_updated = False
    session.commit()
    if branding_updated:
        from app.business.branding_service import invalidate_branding_cache

        invalidate_branding_cache(app_row.tenant_id, previous_version=prev_branding_ver)
    res = _to_logo_response(logo)
    assert res is not None
    return res


def get_my_logo_metadata(session: Session, owner: User) -> LogoResponse:
    app_row = _find_owner_application_and_bind(session, owner.id)
    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == app_row.tenant_id, BusinessLogo.is_active.is_(True)
        )
    ).scalar_one_or_none()
    if logo is None:
        raise AppError(
            code="LOGO_NOT_FOUND", message="No active business logo found.", status_code=404
        )
    res = _to_logo_response(logo)
    assert res is not None
    return res


def get_my_logo_bytes(
    session: Session, owner: User, *, storage: ObjectStorageBackend | None = None
) -> tuple[bytes, str]:
    app_row = _find_owner_application_and_bind(session, owner.id)
    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == app_row.tenant_id, BusinessLogo.is_active.is_(True)
        )
    ).scalar_one_or_none()
    if logo is None:
        raise AppError(
            code="LOGO_NOT_FOUND", message="No active business logo found.", status_code=404
        )
    assert_key_belongs_to_tenant(logo.storage_key, app_row.tenant_id)
    active_storage = storage or get_object_storage()
    data = active_storage.get_object(key=logo.storage_key)
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=owner.id,
        action="logo.viewed",
        resource_type="business_logo",
        resource_id=str(logo.id),
    )
    session.commit()
    return data, logo.mime_type


def delete_my_logo(
    session: Session, owner: User, *, storage: ObjectStorageBackend | None = None
) -> None:
    app_row = _find_owner_application_and_bind(session, owner.id)
    _assert_editable(app_row)
    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == app_row.tenant_id, BusinessLogo.is_active.is_(True)
        )
    ).scalar_one_or_none()
    if logo is None:
        raise AppError(
            code="LOGO_NOT_FOUND", message="No active business logo found.", status_code=404
        )
    logo.is_active = False
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=owner.id,
        action="logo.deleted",
        resource_type="business_logo",
        resource_id=str(logo.id),
    )
    session.commit()
    if storage is not None:
        storage.delete_object(key=logo.storage_key)


def upload_business_document(
    session: Session,
    *,
    owner: User,
    document_type: str,
    raw_bytes: bytes,
    raw_filename: str | None,
    document_number: str | None = None,
    issuing_authority: str | None = None,
    issue_date: date | None = None,
    expiry_date: date | None = None,
    storage: ObjectStorageBackend | None = None,
    scanner: MalwareScanner | None = None,
) -> DocumentResponse:
    app_row = _find_owner_application_and_bind(session, owner.id)
    _assert_editable(app_row)

    sanitized = validate_and_sanitize_document(
        raw_bytes=raw_bytes, raw_filename=raw_filename, scanner=scanner
    )
    active_storage = storage or get_object_storage()
    clean_doc_type = document_type.strip().lower()[:64]
    key = build_document_storage_key(app_row.tenant_id, clean_doc_type, sanitized.extension)
    active_storage.put_object(key=key, data=sanitized.data, content_type=sanitized.mime_type)

    # Retain historical verification records on replacement instead of deleting!
    prev_current = session.execute(
        select(BusinessDocument).where(
            BusinessDocument.tenant_id == app_row.tenant_id,
            BusinessDocument.document_type == clean_doc_type,
            BusinessDocument.is_current.is_(True),
        )
    ).scalar_one_or_none()
    replaces_id: uuid.UUID | None = None
    if prev_current is not None:
        prev_current.is_current = False
        replaces_id = prev_current.id

    doc = BusinessDocument(
        tenant_id=app_row.tenant_id,
        document_type=clean_doc_type,
        document_number=document_number.strip() if document_number else None,
        issuing_authority=issuing_authority.strip() if issuing_authority else None,
        issue_date=issue_date,
        expiry_date=expiry_date,
        storage_key=key,
        original_filename=sanitized.original_filename,
        mime_type=sanitized.mime_type,
        file_size=sanitized.file_size,
        sha256_hex=sanitized.sha256_hex,
        scan_status="clean",
        verification_status="pending",
        replaces_document_id=replaces_id,
        is_current=True,
        uploaded_by=owner.id,
    )
    session.add(doc)
    session.flush()
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=owner.id,
        action="document.replaced" if replaces_id else "document.uploaded",
        resource_type="business_document",
        resource_id=str(doc.id),
        metadata={
            "document_type": clean_doc_type,
            "replaces_id": str(replaces_id) if replaces_id else None,
        },
    )
    session.refresh(doc)
    session.commit()
    return _to_document_response(doc)


def list_my_documents(session: Session, owner: User) -> list[DocumentResponse]:
    app_row = _find_owner_application_and_bind(session, owner.id)
    docs = (
        session.execute(
            select(BusinessDocument)
            .where(BusinessDocument.tenant_id == app_row.tenant_id)
            .order_by(BusinessDocument.is_current.desc(), BusinessDocument.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_to_document_response(d) for d in docs]


def get_my_document_bytes(
    session: Session,
    *,
    owner: User,
    document_id: uuid.UUID,
    storage: ObjectStorageBackend | None = None,
) -> tuple[bytes, str, str]:
    app_row = _find_owner_application_and_bind(session, owner.id)
    doc = session.execute(
        select(BusinessDocument).where(
            BusinessDocument.id == document_id,
            BusinessDocument.tenant_id == app_row.tenant_id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(
            code="DOCUMENT_NOT_FOUND", message="Document was not found.", status_code=404
        )
    assert_key_belongs_to_tenant(doc.storage_key, app_row.tenant_id)
    data = (storage or get_object_storage()).get_object(key=doc.storage_key)
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=owner.id,
        action="document.downloaded",
        resource_type="business_document",
        resource_id=str(doc.id),
    )
    session.commit()
    return data, doc.mime_type, doc.original_filename


def delete_my_document(session: Session, *, owner: User, document_id: uuid.UUID) -> None:
    app_row = _find_owner_application_and_bind(session, owner.id)
    _assert_editable(app_row)
    doc = session.execute(
        select(BusinessDocument).where(
            BusinessDocument.id == document_id,
            BusinessDocument.tenant_id == app_row.tenant_id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(
            code="DOCUMENT_NOT_FOUND", message="Document was not found.", status_code=404
        )
    doc.is_current = False
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=owner.id,
        action="document.removed",
        resource_type="business_document",
        resource_id=str(doc.id),
    )
    session.commit()


def submit_my_application(session: Session, *, owner: User) -> OnboardingApplicationResponse:
    app_row = _find_owner_application_and_bind(session, owner.id)
    _assert_editable(app_row)

    response = assemble_application_response(session, app_row)
    if response.missing_items:
        raise AppError(
            code="ONBOARDING_INCOMPLETE",
            message="Complete all mandatory requirements before submitting.",
            status_code=status.HTTP_400_BAD_REQUEST,
            details=[{"field": "requirements", "message": item} for item in response.missing_items],
        )

    prev = app_row.application_status
    now = _utc_now()
    app_row.application_status = "submitted"
    app_row.current_step = 7
    app_row.submitted_at = now
    app_row.rejection_reason = None

    session.add(
        BusinessVerificationHistory(
            tenant_id=app_row.tenant_id,
            application_id=app_row.id,
            previous_status=prev,
            new_status="submitted",
            action="application.submitted" if prev == "draft" else "application.resubmitted",
            comments="Application submitted for administrator verification.",
            performed_by=owner.id,
        )
    )
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=owner.id,
        action="onboarding.submitted",
        resource_type="onboarding_application",
        resource_id=str(app_row.id),
    )
    final = assemble_application_response(session, app_row)
    session.commit()
    return final


def get_my_application_status(session: Session, owner: User) -> OnboardingStatusResponse:
    app_row = _find_owner_application_and_bind(session, owner.id)
    assembled = assemble_application_response(session, app_row)
    history = (
        session.execute(
            select(BusinessVerificationHistory)
            .where(BusinessVerificationHistory.application_id == app_row.id)
            .order_by(BusinessVerificationHistory.created_at.desc())
        )
        .scalars()
        .all()
    )
    return OnboardingStatusResponse(
        application_id=assembled.id,
        tenant_id=assembled.tenant_id,
        tenant_status=assembled.tenant_status,
        application_status=assembled.application_status,
        submitted_at=assembled.submitted_at,
        approved_at=assembled.approved_at,
        rejected_at=assembled.rejected_at,
        activated_at=assembled.activated_at,
        rejection_reason=assembled.rejection_reason,
        has_logo=assembled.logo is not None,
        missing_items=assembled.missing_items,
        documents=assembled.documents,
        verification_history=[
            VerificationHistoryOut(
                id=h.id,
                previous_status=h.previous_status,
                new_status=h.new_status,
                action=h.action,
                comments=h.comments,
                performed_by=h.performed_by,
                created_at=h.created_at,
            )
            for h in history
        ],
        workspace_ready=(
            assembled.application_status == "approved" and assembled.tenant_status == "active"
        ),
    )
