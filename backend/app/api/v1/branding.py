"""Dynamic tenant branding & logo palette endpoints under /api/v1/branding."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    AuthenticatedContext,
    get_current_auth,
    require_active_tenant_id,
)
from app.business.branding_schemas import (
    BrandingResponse,
    PreviewBrandingRequest,
    PreviewBrandingResponse,
    UpdateBrandingRequest,
)
from app.business.branding_service import (
    get_branding_for_tenant,
    get_workspace_logo_bytes,
    preview_branding_palette,
    regenerate_branding_for_tenant,
    replace_workspace_logo_and_rebrand,
    update_branding_for_tenant,
)
from app.business.file_security import CropRegion
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.database.session import get_db

router = APIRouter(prefix="/branding", tags=["Dynamic Branding"])


async def _read_bounded(upload: UploadFile, max_bytes: int) -> bytes:
    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise AppError(
            code="FILE_TOO_LARGE",
            message=f"Uploaded file exceeds the {max_bytes // (1024 * 1024)} MB limit.",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )
    return data


@router.get(
    "",
    response_model=BrandingResponse,
    summary="Fetch active workspace branding, light/dark palettes, and CSS variables",
)
def get_branding(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BrandingResponse:
    tenant_id = require_active_tenant_id(auth)
    return get_branding_for_tenant(db, user_id=auth.user.id, tenant_id=tenant_id)


@router.put(
    "",
    response_model=BrandingResponse,
    summary="Customize workspace brand colors or theme mode (owner/admin only)",
)
def update_branding(
    payload: UpdateBrandingRequest,
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BrandingResponse:
    tenant_id = require_active_tenant_id(auth)
    return update_branding_for_tenant(
        db, user_id=auth.user.id, tenant_id=tenant_id, payload=payload
    )


@router.post(
    "/regenerate",
    response_model=BrandingResponse,
    summary="Restore branding palette automatically extracted from the active business logo",
)
def regenerate_branding(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> BrandingResponse:
    tenant_id = require_active_tenant_id(auth)
    return regenerate_branding_for_tenant(db, user_id=auth.user.id, tenant_id=tenant_id)


@router.post(
    "/preview",
    response_model=PreviewBrandingResponse,
    summary="Preview WCAG-accessible light/dark palettes for candidate hex colors without saving",
)
def preview_branding(
    payload: PreviewBrandingRequest,
    _auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
) -> PreviewBrandingResponse:
    return preview_branding_palette(payload)


@router.get(
    "/logo",
    summary="Stream active workspace logo bytes (tenant-isolated, audited)",
)
def get_branding_logo(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    tenant_id = require_active_tenant_id(auth)
    data, mime_type = get_workspace_logo_bytes(db, user_id=auth.user.id, tenant_id=tenant_id)
    return Response(
        content=data,
        media_type=mime_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post(
    "/logo",
    response_model=BrandingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Replace active workspace logo and re-extract branding colors (owner/admin only)",
)
async def replace_branding_logo(
    auth: Annotated[AuthenticatedContext, Depends(get_current_auth)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
    crop_x: int | None = Form(default=None),
    crop_y: int | None = Form(default=None),
    crop_width: int | None = Form(default=None),
    crop_height: int | None = Form(default=None),
) -> BrandingResponse:
    tenant_id = require_active_tenant_id(auth)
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
    return replace_workspace_logo_and_rebrand(
        db,
        user_id=auth.user.id,
        tenant_id=tenant_id,
        raw_bytes=raw_bytes,
        raw_filename=file.filename,
        crop=crop,
    )
