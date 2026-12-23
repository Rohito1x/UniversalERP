"""Platform administrator onboarding verification routes under /api/v1/admin/onboarding."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, require_platform_admin
from app.business.schemas import (
    AdminApplicationDetailResponse,
    AdminApplicationListResponse,
    AdminApproveRequest,
    AdminInfoRequest,
    AdminNoteRequest,
    AdminReasonRequest,
    CreateDocumentRequirementRequest,
    DocumentRequirementOut,
    DocumentResponse,
)
from app.business.verification_service import (
    add_internal_note_admin,
    approve_and_activate_application,
    approve_document_admin,
    create_document_requirement_admin,
    get_application_detail_admin,
    get_application_logo_bytes_admin,
    get_document_bytes_admin,
    list_applications_admin,
    list_document_requirements_admin,
    reject_application_admin,
    reject_document_admin,
    request_information_admin,
    start_review_admin,
)
from app.database.session import get_db

router = APIRouter(prefix="/admin/onboarding", tags=["Admin Verification"])


@router.get(
    "/applications",
    response_model=AdminApplicationListResponse,
    summary="Search and filter onboarding verification applications",
)
def list_applications(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: str | None = Query(default=None, alias="status"),
    country_id: uuid.UUID | None = Query(default=None),
    industry_id: uuid.UUID | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> AdminApplicationListResponse:
    return list_applications_admin(
        db,
        admin=auth.user,
        status_filter=status_filter,
        country_id=country_id,
        industry_id=industry_id,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/applications/{application_id}",
    response_model=AdminApplicationDetailResponse,
    summary="Inspect complete onboarding application (audited)",
)
def get_application(
    application_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminApplicationDetailResponse:
    return get_application_detail_admin(db, admin=auth.user, application_id=application_id)


@router.get(
    "/applications/{application_id}/logo",
    summary="Stream pending/verified business logo for admin review (audited)",
)
def view_application_logo(
    application_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    data, mime_type = get_application_logo_bytes_admin(
        db, admin=auth.user, application_id=application_id
    )
    return Response(
        content=data,
        media_type=mime_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.get(
    "/documents/{document_id}/content",
    summary="Download/preview legal document for admin review (audited)",
)
def view_document(
    document_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    data, mime_type, filename = get_document_bytes_admin(
        db, admin=auth.user, document_id=document_id
    )
    return Response(
        content=data,
        media_type=mime_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post(
    "/applications/{application_id}/start-review",
    response_model=AdminApplicationDetailResponse,
    summary="Transition submitted application into under_review",
)
def start_review(
    application_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminApplicationDetailResponse:
    return start_review_admin(db, admin=auth.user, application_id=application_id)


@router.post(
    "/applications/{application_id}/request-information",
    response_model=AdminApplicationDetailResponse,
    summary="Request additional information from the business owner",
)
def request_information(
    application_id: uuid.UUID,
    payload: AdminInfoRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminApplicationDetailResponse:
    return request_information_admin(
        db, admin=auth.user, application_id=application_id, comments=payload.comments
    )


@router.post(
    "/applications/{application_id}/approve",
    response_model=AdminApplicationDetailResponse,
    summary="Approve application and atomically activate tenant workspace (idempotent)",
)
def approve_application(
    application_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    payload: AdminApproveRequest | None = None,
) -> AdminApplicationDetailResponse:
    return approve_and_activate_application(
        db,
        admin=auth.user,
        application_id=application_id,
        comments=payload.comments if payload else None,
    )


@router.post(
    "/applications/{application_id}/reject",
    response_model=AdminApplicationDetailResponse,
    summary="Reject application with mandatory reason",
)
def reject_application(
    application_id: uuid.UUID,
    payload: AdminReasonRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminApplicationDetailResponse:
    return reject_application_admin(
        db, admin=auth.user, application_id=application_id, reason=payload.reason
    )


@router.post(
    "/applications/{application_id}/notes",
    response_model=AdminApplicationDetailResponse,
    summary="Append internal administrative note (hidden from applicant)",
)
def add_note(
    application_id: uuid.UUID,
    payload: AdminNoteRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminApplicationDetailResponse:
    return add_internal_note_admin(
        db, admin=auth.user, application_id=application_id, note=payload.note
    )


@router.post(
    "/documents/{document_id}/approve",
    response_model=DocumentResponse,
    summary="Approve a legal verification document",
)
def approve_document(
    document_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentResponse:
    return approve_document_admin(db, admin=auth.user, document_id=document_id)


@router.post(
    "/documents/{document_id}/reject",
    response_model=DocumentResponse,
    summary="Reject a legal verification document with mandatory reason",
)
def reject_document(
    document_id: uuid.UUID,
    payload: AdminReasonRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentResponse:
    return reject_document_admin(
        db, admin=auth.user, document_id=document_id, reason=payload.reason
    )


@router.get(
    "/document-requirements",
    response_model=list[DocumentRequirementOut],
    summary="List configurable document requirement rules",
)
def list_requirements(
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    country_id: uuid.UUID | None = Query(default=None),
) -> list[DocumentRequirementOut]:
    return list_document_requirements_admin(db, admin=auth.user, country_id=country_id)


@router.post(
    "/document-requirements",
    response_model=DocumentRequirementOut,
    status_code=status.HTTP_201_CREATED,
    summary="Configure a new dynamic document requirement rule",
)
def create_requirement(
    payload: CreateDocumentRequirementRequest,
    auth: Annotated[AuthenticatedContext, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentRequirementOut:
    return create_document_requirement_admin(db, admin=auth.user, payload=payload)
