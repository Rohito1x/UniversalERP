"""Platform admin verification workflow and atomic idempotent tenant activation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record_tenant_event
from app.auth.models import User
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
    Industry,
    OutboxEvent,
)
from app.business.schemas import (
    AdminApplicationDetailResponse,
    AdminApplicationListItem,
    AdminApplicationListResponse,
    CreateDocumentRequirementRequest,
    DocumentRequirementOut,
    DocumentResponse,
    VerificationHistoryOut,
)
from app.business.service import (
    _extract_industry_ids,
    _to_document_response,
    assemble_application_response,
    resolve_document_requirements,
)
from app.business.storage import (
    ObjectStorageBackend,
    assert_key_belongs_to_tenant,
    get_object_storage,
)
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.database.tenant_context import (
    clear_platform_admin_context,
    set_platform_admin_context,
)
from app.tenants.models import Tenant, TenantUser

logger = get_logger("app.business.verification")


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _enqueue_outbox_safe(tenant_id: uuid.UUID, outbox_id: uuid.UUID) -> None:
    try:
        from app.workers.tasks.onboarding import dispatch_outbox_event

        dispatch_outbox_event.delay(str(tenant_id), str(outbox_id))
    except Exception as exc:
        # Reliable outbox row stays 'pending' in PostgreSQL for retry if broker is unavailable.
        logger.warning("outbox_enqueue_deferred", exc_type=type(exc).__name__)


def _build_admin_detail(
    session: Session, app_row: BusinessOnboardingApplication
) -> AdminApplicationDetailResponse:
    base = assemble_application_response(session, app_row, is_admin=True)
    history = (
        session.execute(
            select(BusinessVerificationHistory)
            .where(BusinessVerificationHistory.application_id == app_row.id)
            .order_by(BusinessVerificationHistory.created_at.desc())
        )
        .scalars()
        .all()
    )
    return AdminApplicationDetailResponse(
        **base.model_dump(),
        internal_notes=app_row.internal_notes,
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
    )


def list_applications_admin(
    session: Session,
    *,
    admin: User,
    status_filter: str | None = None,
    country_id: uuid.UUID | None = None,
    industry_id: uuid.UUID | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> AdminApplicationListResponse:
    set_platform_admin_context(session, admin.id)
    try:
        stmt = (
            select(BusinessOnboardingApplication, BusinessProfile, Country)
            .outerjoin(
                BusinessProfile,
                BusinessProfile.tenant_id == BusinessOnboardingApplication.tenant_id,
            )
            .outerjoin(Country, Country.id == BusinessProfile.country_id)
        )
        if status_filter:
            stmt = stmt.where(BusinessOnboardingApplication.application_status == status_filter)
        if country_id:
            stmt = stmt.where(BusinessProfile.country_id == country_id)
        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    BusinessProfile.legal_name.ilike(term),
                    BusinessProfile.trading_name.ilike(term),
                    BusinessProfile.registration_number.ilike(term),
                )
            )
        rows = session.execute(stmt.order_by(BusinessOnboardingApplication.created_at.desc())).all()

        filtered: list[
            tuple[BusinessOnboardingApplication, BusinessProfile | None, Country | None]
        ] = []
        for app_row, prof, ctry in rows:
            if industry_id is not None and industry_id not in _extract_industry_ids(prof):
                continue
            filtered.append((app_row, prof, ctry))

        total = len(filtered)
        start = (page - 1) * page_size
        slice_rows = filtered[start : start + page_size]

        tenant_ids = [r[0].tenant_id for r in slice_rows]
        logo_tenants: set[uuid.UUID] = set()
        if tenant_ids:
            logo_rows = (
                session.execute(
                    select(BusinessLogo.tenant_id).where(
                        BusinessLogo.tenant_id.in_(tenant_ids),
                        BusinessLogo.is_active.is_(True),
                    )
                )
                .scalars()
                .all()
            )
            logo_tenants = set(logo_rows)

        items = [
            AdminApplicationListItem(
                id=app_row.id,
                tenant_id=app_row.tenant_id,
                legal_name=prof.legal_name if prof else "Untitled",
                business_type=prof.business_type if prof else "unknown",
                country_iso=ctry.iso_code if ctry else None,
                application_status=app_row.application_status,
                has_logo=app_row.tenant_id in logo_tenants,
                submitted_at=app_row.submitted_at,
                created_at=app_row.created_at,
            )
            for app_row, prof, ctry in slice_rows
        ]
        return AdminApplicationListResponse(
            items=items, total=total, page=page, page_size=page_size
        )
    finally:
        clear_platform_admin_context(session)


def get_application_detail_admin(
    session: Session, *, admin: User, application_id: uuid.UUID
) -> AdminApplicationDetailResponse:
    set_platform_admin_context(session, admin.id)
    app_row = session.get(BusinessOnboardingApplication, application_id)
    if app_row is None:
        raise AppError(
            code="APPLICATION_NOT_FOUND", message="Application not found.", status_code=404
        )
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=admin.id,
        action="admin.application.viewed",
        resource_type="onboarding_application",
        resource_id=str(app_row.id),
    )
    detail = _build_admin_detail(session, app_row)
    session.commit()
    return detail


def get_application_logo_bytes_admin(
    session: Session,
    *,
    admin: User,
    application_id: uuid.UUID,
    storage: ObjectStorageBackend | None = None,
) -> tuple[bytes, str]:
    set_platform_admin_context(session, admin.id)
    app_row = session.get(BusinessOnboardingApplication, application_id)
    if app_row is None:
        raise AppError(
            code="APPLICATION_NOT_FOUND", message="Application not found.", status_code=404
        )
    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == app_row.tenant_id, BusinessLogo.is_active.is_(True)
        )
    ).scalar_one_or_none()
    if logo is None:
        raise AppError(code="LOGO_NOT_FOUND", message="Logo not found.", status_code=404)
    assert_key_belongs_to_tenant(logo.storage_key, app_row.tenant_id)
    data = (storage or get_object_storage()).get_object(key=logo.storage_key)
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=admin.id,
        action="admin.logo.viewed",
        resource_type="business_logo",
        resource_id=str(logo.id),
    )
    session.commit()
    return data, logo.mime_type


def get_document_bytes_admin(
    session: Session,
    *,
    admin: User,
    document_id: uuid.UUID,
    storage: ObjectStorageBackend | None = None,
) -> tuple[bytes, str, str]:
    set_platform_admin_context(session, admin.id)
    doc = session.get(BusinessDocument, document_id)
    if doc is None:
        raise AppError(code="DOCUMENT_NOT_FOUND", message="Document not found.", status_code=404)
    assert_key_belongs_to_tenant(doc.storage_key, doc.tenant_id)
    data = (storage or get_object_storage()).get_object(key=doc.storage_key)
    record_tenant_event(
        session,
        tenant_id=doc.tenant_id,
        actor_user_id=admin.id,
        action="admin.document.viewed",
        resource_type="business_document",
        resource_id=str(doc.id),
    )
    session.commit()
    return data, doc.mime_type, doc.original_filename


def start_review_admin(
    session: Session, *, admin: User, application_id: uuid.UUID
) -> AdminApplicationDetailResponse:
    set_platform_admin_context(session, admin.id)
    app_row = session.execute(
        select(BusinessOnboardingApplication)
        .where(BusinessOnboardingApplication.id == application_id)
        .with_for_update()
    ).scalar_one_or_none()
    if app_row is None:
        raise AppError(
            code="APPLICATION_NOT_FOUND", message="Application not found.", status_code=404
        )
    if app_row.application_status not in ("submitted", "additional_information_required"):
        raise AppError(
            code="INVALID_STATUS_TRANSITION",
            message=f"Cannot start review from '{app_row.application_status}'.",
            status_code=409,
        )
    prev = app_row.application_status
    app_row.application_status = "under_review"
    app_row.reviewed_at = _utc_now()
    session.add(
        BusinessVerificationHistory(
            tenant_id=app_row.tenant_id,
            application_id=app_row.id,
            previous_status=prev,
            new_status="under_review",
            action="review.started",
            comments="Application entered administrator review.",
            performed_by=admin.id,
        )
    )
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=admin.id,
        action="admin.review.started",
        resource_type="onboarding_application",
        resource_id=str(app_row.id),
    )
    detail = _build_admin_detail(session, app_row)
    session.commit()
    return detail


def approve_document_admin(
    session: Session, *, admin: User, document_id: uuid.UUID
) -> DocumentResponse:
    set_platform_admin_context(session, admin.id)
    doc = session.execute(
        select(BusinessDocument).where(BusinessDocument.id == document_id).with_for_update()
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(code="DOCUMENT_NOT_FOUND", message="Document not found.", status_code=404)
    doc.verification_status = "approved"
    doc.rejection_reason = None
    doc.reviewed_by = admin.id
    doc.reviewed_at = _utc_now()
    record_tenant_event(
        session,
        tenant_id=doc.tenant_id,
        actor_user_id=admin.id,
        action="admin.document.approved",
        resource_type="business_document",
        resource_id=str(doc.id),
    )
    session.refresh(doc)
    session.commit()
    return _to_document_response(doc, is_admin=True)


def reject_document_admin(
    session: Session, *, admin: User, document_id: uuid.UUID, reason: str
) -> DocumentResponse:
    set_platform_admin_context(session, admin.id)
    doc = session.execute(
        select(BusinessDocument).where(BusinessDocument.id == document_id).with_for_update()
    ).scalar_one_or_none()
    if doc is None:
        raise AppError(code="DOCUMENT_NOT_FOUND", message="Document not found.", status_code=404)
    doc.verification_status = "rejected"
    doc.rejection_reason = reason.strip()
    doc.reviewed_by = admin.id
    doc.reviewed_at = _utc_now()
    record_tenant_event(
        session,
        tenant_id=doc.tenant_id,
        actor_user_id=admin.id,
        action="admin.document.rejected",
        resource_type="business_document",
        resource_id=str(doc.id),
        metadata={"reason": doc.rejection_reason},
    )
    session.refresh(doc)
    session.commit()
    return _to_document_response(doc, is_admin=True)


def request_information_admin(
    session: Session, *, admin: User, application_id: uuid.UUID, comments: str
) -> AdminApplicationDetailResponse:
    set_platform_admin_context(session, admin.id)
    app_row = session.execute(
        select(BusinessOnboardingApplication)
        .where(BusinessOnboardingApplication.id == application_id)
        .with_for_update()
    ).scalar_one_or_none()
    if app_row is None:
        raise AppError(
            code="APPLICATION_NOT_FOUND", message="Application not found.", status_code=404
        )
    if app_row.application_status not in ("submitted", "under_review"):
        raise AppError(
            code="INVALID_STATUS_TRANSITION",
            message=f"Cannot request additional information from '{app_row.application_status}'.",
            status_code=409,
        )
    prev = app_row.application_status
    app_row.application_status = "additional_information_required"
    app_row.reviewed_at = _utc_now()
    session.add(
        BusinessVerificationHistory(
            tenant_id=app_row.tenant_id,
            application_id=app_row.id,
            previous_status=prev,
            new_status="additional_information_required",
            action="information.requested",
            comments=comments.strip(),
            performed_by=admin.id,
        )
    )
    outbox = OutboxEvent(
        tenant_id=app_row.tenant_id,
        event_type="onboarding.information_requested",
        payload={"application_id": str(app_row.id), "comments": comments.strip()},
    )
    session.add(outbox)
    session.flush()
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=admin.id,
        action="admin.information.requested",
        resource_type="onboarding_application",
        resource_id=str(app_row.id),
    )
    detail = _build_admin_detail(session, app_row)
    tenant_id, outbox_id = app_row.tenant_id, outbox.id
    session.commit()
    _enqueue_outbox_safe(tenant_id, outbox_id)
    return detail


def reject_application_admin(
    session: Session, *, admin: User, application_id: uuid.UUID, reason: str
) -> AdminApplicationDetailResponse:
    set_platform_admin_context(session, admin.id)
    app_row = session.execute(
        select(BusinessOnboardingApplication)
        .where(BusinessOnboardingApplication.id == application_id)
        .with_for_update()
    ).scalar_one_or_none()
    if app_row is None:
        raise AppError(
            code="APPLICATION_NOT_FOUND", message="Application not found.", status_code=404
        )
    if app_row.owner_user_id == admin.id:
        raise AppError(
            code="SELF_REVIEW_FORBIDDEN",
            message="Administrators cannot reject their own business application.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if app_row.application_status not in (
        "submitted",
        "under_review",
        "additional_information_required",
    ):
        raise AppError(
            code="INVALID_STATUS_TRANSITION",
            message=f"Cannot reject application from '{app_row.application_status}'.",
            status_code=409,
        )

    prev = app_row.application_status
    now = _utc_now()
    app_row.application_status = "rejected"
    app_row.rejected_at = now
    app_row.reviewed_at = now
    app_row.rejection_reason = reason.strip()

    session.add(
        BusinessVerificationHistory(
            tenant_id=app_row.tenant_id,
            application_id=app_row.id,
            previous_status=prev,
            new_status="rejected",
            action="application.rejected",
            comments=reason.strip(),
            performed_by=admin.id,
        )
    )
    outbox = OutboxEvent(
        tenant_id=app_row.tenant_id,
        event_type="onboarding.rejected",
        payload={"application_id": str(app_row.id), "reason": reason.strip()},
    )
    session.add(outbox)
    session.flush()
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=admin.id,
        action="admin.application.rejected",
        resource_type="onboarding_application",
        resource_id=str(app_row.id),
        metadata={"reason": app_row.rejection_reason},
    )
    detail = _build_admin_detail(session, app_row)
    tenant_id, outbox_id = app_row.tenant_id, outbox.id
    session.commit()
    _enqueue_outbox_safe(tenant_id, outbox_id)
    return detail


def approve_and_activate_application(
    session: Session,
    *,
    admin: User,
    application_id: uuid.UUID,
    comments: str | None = None,
    storage: ObjectStorageBackend | None = None,
) -> AdminApplicationDetailResponse:
    """Atomically verify prerequisites and activate the tenant workspace (idempotent)."""
    set_platform_admin_context(session, admin.id)

    app_row = session.execute(
        select(BusinessOnboardingApplication)
        .where(BusinessOnboardingApplication.id == application_id)
        .with_for_update()
    ).scalar_one_or_none()
    if app_row is None:
        raise AppError(
            code="APPLICATION_NOT_FOUND", message="Application not found.", status_code=404
        )

    if app_row.owner_user_id == admin.id:
        raise AppError(
            code="SELF_APPROVAL_FORBIDDEN",
            message="Segregation of duties: owners cannot approve their own application.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    tenant = session.execute(
        select(Tenant).where(Tenant.id == app_row.tenant_id).with_for_update()
    ).scalar_one_or_none()
    if tenant is None:
        raise AppError(code="TENANT_NOT_FOUND", message="Linked tenant missing.", status_code=404)

    # Idempotency guard: duplicate approval returns cleanly without duplicate activation events.
    if app_row.application_status == "approved" and tenant.status == "active":
        return _build_admin_detail(session, app_row)

    if app_row.application_status not in ("submitted", "under_review"):
        raise AppError(
            code="INVALID_STATUS_TRANSITION",
            message=(
                f"Cannot approve application in status '{app_row.application_status}'. "
                "Application must be submitted or under review."
            ),
            status_code=status.HTTP_409_CONFLICT,
        )

    # Re-verify mandatory logo, required approved documents, owner identity, and profile.
    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == app_row.tenant_id,
            BusinessLogo.is_active.is_(True),
            BusinessLogo.scan_status == "clean",
        )
    ).scalar_one_or_none()
    if logo is None:
        raise AppError(
            code="MANDATORY_LOGO_MISSING",
            message="Cannot activate workspace without a clean active business logo.",
            status_code=400,
        )

    profile = session.execute(
        select(BusinessProfile).where(BusinessProfile.tenant_id == app_row.tenant_id)
    ).scalar_one_or_none()
    if profile is None:
        raise AppError(
            code="BUSINESS_PROFILE_MISSING", message="Business profile missing.", status_code=400
        )

    tax = session.execute(
        select(BusinessTaxProfile).where(BusinessTaxProfile.tenant_id == app_row.tenant_id)
    ).scalar_one_or_none()
    owner = session.get(User, app_row.owner_user_id)
    if owner is None or not owner.is_active or owner.is_suspended:
        raise AppError(
            code="OWNER_UNAVAILABLE",
            message="Business owner account is missing, inactive, or suspended.",
            status_code=409,
        )

    industry_ids = _extract_industry_ids(profile)
    reqs = resolve_document_requirements(
        session,
        country_id=profile.country_id,
        industry_ids=industry_ids,
        business_type=profile.business_type,
    )
    current_docs = list(
        session.execute(
            select(BusinessDocument).where(
                BusinessDocument.tenant_id == app_row.tenant_id,
                BusinessDocument.is_current.is_(True),
            )
        )
        .scalars()
        .all()
    )
    is_vat_reg = bool(tax.is_vat_registered) if tax else False
    unapproved: list[str] = []
    for req in reqs:
        cond = (req.validity_rules or {}).get("conditional_field")
        needed = req.is_required or (cond == "is_vat_registered" and is_vat_reg)
        if not needed:
            continue
        approved_match = any(
            d.document_type == req.document_type and d.verification_status == "approved"
            for d in current_docs
        )
        if not approved_match:
            unapproved.append(req.display_name)
    if unapproved:
        raise AppError(
            code="REQUIRED_DOCUMENTS_NOT_APPROVED",
            message="All required legal documents must be approved before activation.",
            status_code=400,
            details=[
                {"field": "documents", "message": f"Not approved: {name}"} for name in unapproved
            ],
        )

    # Ensure owner membership exists & is active owner
    membership = session.execute(
        select(TenantUser).where(
            TenantUser.tenant_id == tenant.id,
            TenantUser.user_id == owner.id,
        )
    ).scalar_one_or_none()
    now = _utc_now()
    if membership is None:
        membership = TenantUser(
            tenant_id=tenant.id,
            user_id=owner.id,
            membership_role="owner",
            membership_status="active",
            joined_at=now,
        )
        session.add(membership)
    else:
        membership.membership_role = "owner"
        membership.membership_status = "active"
        if membership.joined_at is None:
            membership.joined_at = now

    # Initialize planned module configuration reference from selected industries (Phase 4 ready)
    planned_modules: list[str] = []
    if industry_ids:
        ind_rows = (
            session.execute(select(Industry).where(Industry.id.in_(industry_ids))).scalars().all()
        )
        for ind in ind_rows:
            for mod in ind.default_modules or []:
                if mod not in planned_modules:
                    planned_modules.append(mod)

    # Phase 4 atomic initialization: branding from active logo + industry modules + DAG deps
    from app.business.branding_service import (
        ensure_tenant_branding_row,
        extract_and_upsert_branding_for_logo,
        invalidate_branding_cache,
    )
    from app.modules.service import auto_activate_for_tenant, invalidate_tenant_modules_cache

    module_init_result = auto_activate_for_tenant(
        session,
        tenant_id=tenant.id,
        industry_ids=industry_ids,
        actor_user_id=admin.id,
    )

    # Bind primary Industry Platform & owner access record on activation
    from app.platforms.service import assign_default_platform_for_tenant

    primary_ind_slug = None
    if industry_ids:
        first_ind = session.get(Industry, industry_ids[0])
        if first_ind is not None:
            primary_ind_slug = first_ind.slug
    assign_default_platform_for_tenant(
        session,
        tenant_id=tenant.id,
        owner_user_id=owner.id,
        industry_slug=primary_ind_slug,
        actor_user_id=admin.id,
    )

    try:
        assert_key_belongs_to_tenant(logo.storage_key, tenant.id)
        logo_bytes = (storage or get_object_storage()).get_object(key=logo.storage_key)
        branding_row = extract_and_upsert_branding_for_logo(
            session,
            tenant_id=tenant.id,
            logo=logo,
            logo_bytes=logo_bytes,
            actor_user_id=admin.id,
            force_auto=False,
        )
    except Exception as exc:
        logger.warning("activation_branding_logo_fallback", exc_type=type(exc).__name__)
        branding_row = ensure_tenant_branding_row(session, tenant_id=tenant.id, storage=None)

    biz_settings = session.execute(
        select(BusinessSettings).where(BusinessSettings.tenant_id == tenant.id)
    ).scalar_one_or_none()
    if biz_settings is None:
        biz_settings = BusinessSettings(tenant_id=tenant.id)
        session.add(biz_settings)
    tax_cfg = dict(biz_settings.default_tax_configuration or {})
    tax_cfg["initialized_industry_modules"] = module_init_result["activated"]
    tax_cfg["skipped_industry_modules"] = module_init_result["skipped"]
    tax_cfg["active_logo_id"] = str(logo.id)
    tax_cfg["brand_primary_color"] = branding_row.primary_color
    biz_settings.default_tax_configuration = tax_cfg
    if not biz_settings.invoice_numbering_preferences:
        biz_settings.invoice_numbering_preferences = {
            "prefix": biz_settings.invoice_prefix,
            "start_number": 1,
            "reset_per_fiscal_year": True,
        }

    # Activate tenant & mark application approved in the EXACT same transaction!
    prev = app_row.application_status
    tenant.status = "active"
    tenant.tenant_name = profile.legal_name
    app_row.application_status = "approved"
    app_row.reviewed_at = now
    app_row.approved_at = now
    app_row.activated_at = now
    app_row.rejection_reason = None

    session.add(
        BusinessVerificationHistory(
            tenant_id=tenant.id,
            application_id=app_row.id,
            previous_status=prev,
            new_status="approved",
            action="application.approved",
            comments=comments or "Application approved and tenant workspace activated.",
            performed_by=admin.id,
        )
    )
    outbox = OutboxEvent(
        tenant_id=tenant.id,
        event_type="onboarding.approved",
        payload={
            "application_id": str(app_row.id),
            "owner_user_id": str(owner.id),
            "tenant_id": str(tenant.id),
            "planned_modules": planned_modules,
            "activated_modules": module_init_result["activated"],
            "skipped_modules": module_init_result["skipped"],
            "primary_color": branding_row.primary_color,
        },
    )
    session.add(outbox)
    session.flush()
    record_tenant_event(
        session,
        tenant_id=tenant.id,
        actor_user_id=admin.id,
        action="tenant.activated",
        resource_type="tenant",
        resource_id=str(tenant.id),
        metadata={
            "application_id": str(app_row.id),
            "planned_modules": planned_modules,
            "activated_modules": module_init_result["activated"],
            "skipped_modules": module_init_result["skipped"],
            "primary_color": branding_row.primary_color,
        },
    )

    detail = _build_admin_detail(session, app_row)
    tenant_id, outbox_id = tenant.id, outbox.id
    session.commit()
    invalidate_branding_cache(tenant_id)
    invalidate_tenant_modules_cache(tenant_id)
    _enqueue_outbox_safe(tenant_id, outbox_id)
    return detail


def add_internal_note_admin(
    session: Session, *, admin: User, application_id: uuid.UUID, note: str
) -> AdminApplicationDetailResponse:
    set_platform_admin_context(session, admin.id)
    app_row = session.execute(
        select(BusinessOnboardingApplication)
        .where(BusinessOnboardingApplication.id == application_id)
        .with_for_update()
    ).scalar_one_or_none()
    if app_row is None:
        raise AppError(
            code="APPLICATION_NOT_FOUND", message="Application not found.", status_code=404
        )
    timestamp = _utc_now().strftime("%Y-%m-%d %H:%M UTC")
    entry = f"[{timestamp} | {admin.email}] {note.strip()}"
    app_row.internal_notes = (
        f"{app_row.internal_notes}\n{entry}" if app_row.internal_notes else entry
    )
    record_tenant_event(
        session,
        tenant_id=app_row.tenant_id,
        actor_user_id=admin.id,
        action="admin.note.added",
        resource_type="onboarding_application",
        resource_id=str(app_row.id),
    )
    detail = _build_admin_detail(session, app_row)
    session.commit()
    return detail


def list_document_requirements_admin(
    session: Session, *, admin: User, country_id: uuid.UUID | None = None
) -> list[DocumentRequirementOut]:
    set_platform_admin_context(session, admin.id)
    try:
        stmt = select(BusinessDocumentRequirement).order_by(
            BusinessDocumentRequirement.document_type.asc()
        )
        if country_id is not None:
            stmt = stmt.where(BusinessDocumentRequirement.country_id == country_id)
        rows = session.execute(stmt).scalars().all()
        return [DocumentRequirementOut.model_validate(r) for r in rows]
    finally:
        clear_platform_admin_context(session)


def create_document_requirement_admin(
    session: Session, *, admin: User, payload: CreateDocumentRequirementRequest
) -> DocumentRequirementOut:
    set_platform_admin_context(session, admin.id)
    try:
        req = BusinessDocumentRequirement(
            country_id=payload.country_id,
            industry_id=payload.industry_id,
            business_type=payload.business_type,
            document_type=payload.document_type.strip().lower(),
            display_name=payload.display_name.strip(),
            is_required=payload.is_required,
            validity_rules=payload.validity_rules,
            is_active=True,
        )
        session.add(req)
        session.flush()
        session.refresh(req)
        out = DocumentRequirementOut.model_validate(req)
        session.commit()
        return out
    finally:
        clear_platform_admin_context(session)


def count_pending_applications_admin(session: Session, *, admin: User) -> int:
    set_platform_admin_context(session, admin.id)
    try:
        return int(
            session.execute(
                select(func.count(BusinessOnboardingApplication.id)).where(
                    BusinessOnboardingApplication.application_status.in_(
                        ("submitted", "under_review")
                    )
                )
            ).scalar_one()
        )
    finally:
        clear_platform_admin_context(session)
