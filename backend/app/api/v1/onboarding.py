"""Business onboarding, logo, and legal document routes under /api/v1/onboarding."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthenticatedContext, get_current_auth
from app.auth.schemas import MessageResponse
from app.business.file_security import CropRegion
from app.business.schemas import (
    CreateApplicationRequest,
    DocumentRequirementOut,
    DocumentResponse,
    LogoResponse,
    OnboardingApplicationResponse,
    OnboardingStatusResponse,
    ReferenceDataResponse,
    UpdateApplicationDraftRequest,
)
from app.business.service import (
    create_onboarding_application,
    delete_my_document,
    delete_my_logo,
    get_my_application,
    get_my_application_status,
    get_my_document_bytes,
    get_my_logo_bytes,
    get_my_logo_metadata,
    get_reference_data,
    list_my_documents,
    resolve_document_requirements,
    submit_my_application,
    update_my_application_draft,
    upload_business_document,
    upload_business_logo,
)
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.database.session import get_db

router = APIRouter(prefix="/onboarding", tags=["Business Onboarding"])


async def _read_bounded(upload: UploadFile, max_bytes: int) -> bytes:
    """Read upload with hard ceiling (+1 sentinel) to prevent RAM exhaustion."""
    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AppError(
            code="FILE_TOO_LARGE",
            message=f"Uploaded file exceeds the {max_bytes // (1024 * 1024)} MB limit.",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )
    return data


@router.get(
    "/reference-data",
    response_model=ReferenceDataResponse,
    summary="Countries, Nepal geo divisions, industries, and business types",
)
def reference_data(
    _auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> ReferenceDataResponse:
    return get_reference_data(db)


@router.post(
    "/applications",
    response_model=OnboardingApplicationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start a new business onboarding draft application",
)
def create_application(
    payload: CreateApplicationRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> OnboardingApplicationResponse:
    return create_onboarding_application(db, owner=auth.user, payload=payload)


@router.get(
    "/applications/me",
    response_model=OnboardingApplicationResponse,
    summary="Fetch the authenticated owner's current onboarding application",
)
def get_application_me(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> OnboardingApplicationResponse:
    return get_my_application(db, auth.user)


@router.put(
    "/applications/me",
    response_model=OnboardingApplicationResponse,
    summary="Save draft updates to the current onboarding application",
)
def update_application_me(
    payload: UpdateApplicationDraftRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> OnboardingApplicationResponse:
    return update_my_application_draft(db, owner=auth.user, payload=payload)


@router.post(
    "/applications/me/submit",
    response_model=OnboardingApplicationResponse,
    summary="Validate mandatory logo, required documents, and submit for verification",
)
def submit_application_me(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> OnboardingApplicationResponse:
    return submit_my_application(db, owner=auth.user)


@router.get(
    "/applications/me/status",
    response_model=OnboardingStatusResponse,
    summary="Get verification status, document statuses, missing items, and history",
)
def application_status_me(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> OnboardingStatusResponse:
    return get_my_application_status(db, auth.user)


@router.post(
    "/logo",
    response_model=LogoResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload or replace the mandatory business logo (PNG/JPEG, sanitized & re-encoded)",
)
async def upload_logo(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
    crop_x: int | None = Form(default=None),
    crop_y: int | None = Form(default=None),
    crop_width: int | None = Form(default=None),
    crop_height: int | None = Form(default=None),
) -> LogoResponse:
    raw_bytes = await _read_bounded(file, get_settings().logo_max_bytes)
    crop: CropRegion | None = None
    if all(v is not None for v in (crop_x, crop_y, crop_width, crop_height)):
        assert (
            crop_x is not None
            and crop_y is not None
            and crop_width is not None
            and crop_height is not None
        )
        crop = CropRegion(x=crop_x, y=crop_y, width=crop_width, height=crop_height)
    return upload_business_logo(
        db,
        owner=auth.user,
        raw_bytes=raw_bytes,
        raw_filename=file.filename,
        crop=crop,
    )


@router.get(
    "/logo",
    response_model=LogoResponse,
    summary="Get active business logo metadata",
)
def get_logo(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> LogoResponse:
    return get_my_logo_metadata(db, auth.user)


@router.get(
    "/logo/content",
    summary="Stream active private business logo bytes (authenticated, audited)",
)
def get_logo_content(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    data, mime_type = get_my_logo_bytes(db, auth.user)
    return Response(
        content=data,
        media_type=mime_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete(
    "/logo",
    response_model=MessageResponse,
    summary="Remove active logo while application is editable",
)
def remove_logo(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    delete_my_logo(db, auth.user)
    return MessageResponse(message="Business logo removed.")


@router.get(
    "/document-requirements",
    response_model=list[DocumentRequirementOut],
    summary="Resolve required legal documents by country, industries, and business type",
)
def document_requirements(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    country_id: uuid.UUID | None = Query(default=None),
    industry_id: list[uuid.UUID] = Query(default=[]),
    business_type: str | None = Query(default=None),
) -> list[DocumentRequirementOut]:
    if country_id is None:
        app_resp = get_my_application(db, auth.user)
        return app_resp.requirements
    reqs = resolve_document_requirements(
        db,
        country_id=country_id,
        industry_ids=industry_id,
        business_type=business_type,
    )
    return [DocumentRequirementOut.model_validate(r) for r in reqs]


@router.post(
    "/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload or replace a legal verification document (retains history)",
)
async def upload_document(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    document_type: str = Form(...),
    file: UploadFile = File(...),
    document_number: str | None = Form(default=None),
    issuing_authority: str | None = Form(default=None),
    issue_date: date | None = Form(default=None),
    expiry_date: date | None = Form(default=None),
) -> DocumentResponse:
    raw_bytes = await _read_bounded(file, get_settings().document_max_bytes)
    return upload_business_document(
        db,
        owner=auth.user,
        document_type=document_type,
        raw_bytes=raw_bytes,
        raw_filename=file.filename,
        document_number=document_number,
        issuing_authority=issuing_authority,
        issue_date=issue_date,
        expiry_date=expiry_date,
    )


@router.get(
    "/documents",
    response_model=list[DocumentResponse],
    summary="List current and historical legal documents for the owner's application",
)
def get_documents(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> list[DocumentResponse]:
    return list_my_documents(db, auth.user)


@router.get(
    "/documents/{document_id}/content",
    summary="Download/preview private legal document (authenticated, tenant-scoped, audited)",
)
def download_document(
    document_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    data, mime_type, filename = get_my_document_bytes(db, owner=auth.user, document_id=document_id)
    return Response(
        content=data,
        media_type=mime_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.delete(
    "/documents/{document_id}",
    response_model=MessageResponse,
    summary="Remove a document from active checklist (retains history) while editable",
)
def remove_document(
    document_id: uuid.UUID,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> MessageResponse:
    delete_my_document(db, owner=auth.user, document_id=document_id)
    return MessageResponse(message="Document removed from current checklist.")
