"""Tenant-scoped dynamic branding service with safe logo processing and versioned Redis cache."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_tenant_event
from app.business.branding_schemas import (
    BrandingResponse,
    PreviewBrandingRequest,
    PreviewBrandingResponse,
    ThemeMode,
    ThemeSource,
    UpdateBrandingRequest,
)
from app.business.color_engine import (
    DEFAULT_ACCENT,
    DEFAULT_PRIMARY,
    DEFAULT_SECONDARY,
    build_theme_palettes,
    extract_palette_from_image_bytes,
    shift_hsl,
)
from app.business.file_security import CropRegion, MalwareScanner, validate_and_sanitize_logo
from app.business.models import BusinessLogo, TenantBranding
from app.business.storage import (
    ObjectStorageBackend,
    assert_key_belongs_to_tenant,
    build_logo_storage_key,
    get_object_storage,
)
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.database.redis import build_tenant_key, get_redis_client
from app.tenants.service import resolve_authorized_tenant

logger = get_logger("app.business.branding")

_CACHE_TTL_SECONDS = 300


def palette_to_css_variables(palette: dict[str, Any]) -> dict[str, str]:
    """Emit standardized --brand-* CSS custom properties plus --tenant-* aliases."""
    return {
        "--brand-primary": str(palette["primary_color"]),
        "--brand-primary-text": str(palette["primary_text_color"]),
        "--brand-secondary": str(palette["secondary_color"]),
        "--brand-accent": str(palette["accent_color"]),
        "--brand-background": str(palette["background_color"]),
        "--brand-surface": str(palette["surface_color"]),
        "--brand-card": str(palette["card_bg"]),
        "--brand-sidebar": str(palette["sidebar_color"]),
        "--brand-sidebar-text": str(palette["sidebar_text"]),
        "--brand-sidebar-muted": str(palette["sidebar_muted"]),
        "--brand-header": str(palette["header_color"]),
        "--brand-header-text": str(palette["header_text"]),
        "--brand-text": str(palette["text_color"]),
        "--brand-muted": str(palette["muted_color"]),
        "--brand-border": str(palette["border_color"]),
        "--brand-success": str(palette["success_color"]),
        "--brand-warning": str(palette["warning_color"]),
        "--brand-error": str(palette["error_color"]),
        "--brand-button-bg": str(palette["button_bg"]),
        "--brand-button-text": str(palette["button_text"]),
        # Legacy/global aliases documented in ARCHITECTURE.md
        "--tenant-primary": str(palette["primary_color"]),
        "--tenant-secondary": str(palette["secondary_color"]),
        "--tenant-accent": str(palette["accent_color"]),
        "--tenant-background": str(palette["background_color"]),
        "--tenant-text": str(palette["text_color"]),
    }


def _to_branding_response(row: TenantBranding) -> BrandingResponse:
    light = dict(row.light_theme or {})
    dark = dict(row.dark_theme or {})
    if "primary_text_color" not in light:
        light, dark = build_theme_palettes(row.primary_color, row.secondary_color, row.accent_color)
    logo_url = "/api/v1/branding/logo" if row.logo_id is not None else None
    mode: ThemeMode = row.theme_mode if row.theme_mode in ("light", "dark", "system") else "system"  # type: ignore[assignment]
    source: ThemeSource = (
        row.theme_source if row.theme_source in ("auto", "manual", "default") else "default"  # type: ignore[assignment]
    )
    return BrandingResponse(
        tenant_id=row.tenant_id,
        logo_id=row.logo_id,
        logo_url=logo_url,
        primary_color=row.primary_color,
        secondary_color=row.secondary_color,
        accent_color=row.accent_color,
        background_color=row.background_color,
        surface_color=row.surface_color,
        sidebar_color=row.sidebar_color,
        header_color=row.header_color,
        text_color=row.text_color,
        muted_color=row.muted_color,
        border_color=row.border_color,
        light_theme=light,
        dark_theme=dark,
        extracted_palette=dict(row.extracted_palette or {}),
        css_variables_light=palette_to_css_variables(light),
        css_variables_dark=palette_to_css_variables(dark),
        theme_mode=mode,
        theme_source=source,
        version=row.version,
        updated_at=row.updated_at,
    )


def _read_branding_cache(tenant_id: uuid.UUID) -> BrandingResponse | None:
    try:
        client = get_redis_client()
        ver_key = build_tenant_key(tenant_id, "branding", "latest_ver")
        ver = client.get(ver_key)
        if not ver:
            return None
        raw = client.get(build_tenant_key(tenant_id, "branding", f"v{ver}"))
        if not raw:
            return None
        return BrandingResponse.model_validate(json.loads(str(raw)))
    except Exception as exc:
        logger.warning("branding_cache_read_skipped", exc_type=type(exc).__name__)
        return None


def _write_branding_cache(resp: BrandingResponse) -> None:
    try:
        client = get_redis_client()
        ver_key = build_tenant_key(resp.tenant_id, "branding", "latest_ver")
        data_key = build_tenant_key(resp.tenant_id, "branding", f"v{resp.version}")
        client.setex(data_key, _CACHE_TTL_SECONDS, resp.model_dump_json())
        client.setex(ver_key, _CACHE_TTL_SECONDS, str(resp.version))
    except Exception as exc:
        logger.warning("branding_cache_write_skipped", exc_type=type(exc).__name__)


def invalidate_branding_cache(tenant_id: uuid.UUID, previous_version: int | None = None) -> None:
    """Safely evict tenant-scoped branding cache keys without touching other tenants."""
    try:
        client = get_redis_client()
        ver_key = build_tenant_key(tenant_id, "branding", "latest_ver")
        old_ver = client.get(ver_key)
        keys = [ver_key]
        if old_ver:
            keys.append(build_tenant_key(tenant_id, "branding", f"v{old_ver}"))
        if previous_version is not None:
            keys.append(build_tenant_key(tenant_id, "branding", f"v{previous_version}"))
        client.delete(*set(keys))
    except Exception as exc:
        logger.warning("branding_cache_invalidate_skipped", exc_type=type(exc).__name__)


def _apply_palette_to_row(
    row: TenantBranding,
    *,
    primary: str,
    secondary: str,
    accent: str,
    theme_source: str,
) -> None:
    light, dark = build_theme_palettes(primary, secondary, accent)
    row.primary_color = light["primary_color"]
    row.secondary_color = light["secondary_color"]
    row.accent_color = light["accent_color"]
    row.background_color = light["background_color"]
    row.surface_color = light["surface_color"]
    row.sidebar_color = light["sidebar_color"]
    row.header_color = light["header_color"]
    row.text_color = light["text_color"]
    row.muted_color = light["muted_color"]
    row.border_color = light["border_color"]
    row.light_theme = light
    row.dark_theme = dark
    row.theme_source = theme_source


def extract_and_upsert_branding_for_logo(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    logo: BusinessLogo,
    logo_bytes: bytes,
    actor_user_id: uuid.UUID | None = None,
    force_auto: bool = False,
) -> TenantBranding:
    """Extract logo colors and upsert ``tenant_branding`` inside the caller's transaction."""
    palette = extract_palette_from_image_bytes(logo_bytes)
    existing = session.execute(
        select(TenantBranding).where(TenantBranding.tenant_id == tenant_id)
    ).scalar_one_or_none()

    if existing is None:
        row = TenantBranding(
            tenant_id=tenant_id,
            logo_id=logo.id,
            theme_mode="system",
            extracted_palette=palette.to_dict(),
            version=1,
            primary_color=palette.primary_color,
            secondary_color=palette.secondary_color,
            accent_color=palette.accent_color,
            background_color="#F8FAFC",
            surface_color="#FFFFFF",
            sidebar_color="#0F172A",
            header_color="#FFFFFF",
            text_color="#0F172A",
            muted_color="#475569",
            border_color="#CBD5E1",
        )
        _apply_palette_to_row(
            row,
            primary=palette.primary_color,
            secondary=palette.secondary_color,
            accent=palette.accent_color,
            theme_source="default" if palette.fallback_used else "auto",
        )
        session.add(row)
        session.flush()
    else:
        row = existing
        row.logo_id = logo.id
        row.extracted_palette = palette.to_dict()
        row.version += 1
        if force_auto or row.theme_source != "manual":
            _apply_palette_to_row(
                row,
                primary=palette.primary_color,
                secondary=palette.secondary_color,
                accent=palette.accent_color,
                theme_source="default" if palette.fallback_used else "auto",
            )
        session.flush()

    if actor_user_id is not None:
        record_tenant_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="branding.auto_generated"
            if (force_auto or row.theme_source != "manual")
            else "branding.logo_refreshed",
            resource_type="tenant_branding",
            resource_id=str(row.id),
            metadata={
                "primary_color": row.primary_color,
                "theme_source": row.theme_source,
                "fallback_used": palette.fallback_used,
                "version": row.version,
            },
        )
    return row


def ensure_tenant_branding_row(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    storage: ObjectStorageBackend | None = None,
) -> TenantBranding:
    """Return existing branding row or initialize from active logo / default palette."""
    existing = session.execute(
        select(TenantBranding).where(TenantBranding.tenant_id == tenant_id)
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == tenant_id,
            BusinessLogo.is_active.is_(True),
            BusinessLogo.scan_status == "clean",
        )
    ).scalar_one_or_none()
    if logo is not None:
        try:
            assert_key_belongs_to_tenant(logo.storage_key, tenant_id)
            logo_bytes = (storage or get_object_storage()).get_object(key=logo.storage_key)
            return extract_and_upsert_branding_for_logo(
                session,
                tenant_id=tenant_id,
                logo=logo,
                logo_bytes=logo_bytes,
                force_auto=True,
            )
        except Exception as exc:
            logger.warning("branding_init_logo_read_fallback", exc_type=type(exc).__name__)

    row = TenantBranding(
        tenant_id=tenant_id,
        logo_id=logo.id if logo else None,
        theme_mode="system",
        theme_source="default",
        version=1,
        primary_color=DEFAULT_PRIMARY,
        secondary_color=DEFAULT_SECONDARY,
        accent_color=DEFAULT_ACCENT,
        background_color="#F8FAFC",
        surface_color="#FFFFFF",
        sidebar_color="#0F172A",
        header_color="#FFFFFF",
        text_color="#0F172A",
        muted_color="#475569",
        border_color="#CBD5E1",
        extracted_palette={
            "primary_color": DEFAULT_PRIMARY,
            "secondary_color": DEFAULT_SECONDARY,
            "accent_color": DEFAULT_ACCENT,
            "dominant_swatches": [DEFAULT_PRIMARY, DEFAULT_SECONDARY, DEFAULT_ACCENT],
            "fallback_used": True,
        },
    )
    _apply_palette_to_row(
        row,
        primary=DEFAULT_PRIMARY,
        secondary=DEFAULT_SECONDARY,
        accent=DEFAULT_ACCENT,
        theme_source="default",
    )
    session.add(row)
    session.flush()
    return row


def _require_branding_admin(membership_role: str) -> None:
    if membership_role not in ("owner", "admin"):
        raise AppError(
            code="BRANDING_ADMIN_REQUIRED",
            message="Only workspace owners or admins can modify branding.",
            status_code=403,
        )


def get_branding_for_tenant(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    storage: ObjectStorageBackend | None = None,
) -> BrandingResponse:
    resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    cached = _read_branding_cache(tenant_id)
    if cached is not None:
        return cached

    row = ensure_tenant_branding_row(session, tenant_id=tenant_id, storage=storage)
    session.refresh(row)
    resp = _to_branding_response(row)
    session.commit()
    _write_branding_cache(resp)
    return resp


def update_branding_for_tenant(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    payload: UpdateBrandingRequest,
) -> BrandingResponse:
    _, membership = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    _require_branding_admin(membership.membership_role)

    row = ensure_tenant_branding_row(session, tenant_id=tenant_id)
    prev_version = row.version

    color_changed = any(
        c is not None
        for c in (payload.primary_color, payload.secondary_color, payload.accent_color)
    )
    primary = payload.primary_color or row.primary_color
    secondary = payload.secondary_color or row.secondary_color
    accent = payload.accent_color or row.accent_color

    if color_changed:
        _apply_palette_to_row(
            row,
            primary=primary,
            secondary=secondary,
            accent=accent,
            theme_source="manual",
        )
    if payload.theme_mode is not None:
        row.theme_mode = payload.theme_mode
    row.version += 1

    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        action="branding.updated",
        resource_type="tenant_branding",
        resource_id=str(row.id),
        metadata={
            "primary_color": row.primary_color,
            "secondary_color": row.secondary_color,
            "accent_color": row.accent_color,
            "theme_mode": row.theme_mode,
            "theme_source": row.theme_source,
            "version": row.version,
        },
    )
    session.flush()
    session.refresh(row)
    resp = _to_branding_response(row)
    session.commit()
    invalidate_branding_cache(tenant_id, previous_version=prev_version)
    _write_branding_cache(resp)
    return resp


def regenerate_branding_for_tenant(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    storage: ObjectStorageBackend | None = None,
) -> BrandingResponse:
    _, membership = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    _require_branding_admin(membership.membership_role)

    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == tenant_id,
            BusinessLogo.is_active.is_(True),
            BusinessLogo.scan_status == "clean",
        )
    ).scalar_one_or_none()

    existing = session.execute(
        select(TenantBranding).where(TenantBranding.tenant_id == tenant_id)
    ).scalar_one_or_none()
    prev_version = existing.version if existing is not None else None

    if logo is None:
        row = ensure_tenant_branding_row(session, tenant_id=tenant_id)
        _apply_palette_to_row(
            row,
            primary=DEFAULT_PRIMARY,
            secondary=DEFAULT_SECONDARY,
            accent=DEFAULT_ACCENT,
            theme_source="default",
        )
        row.version += 1
        record_tenant_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            action="branding.reset_default",
            resource_type="tenant_branding",
            resource_id=str(row.id),
            metadata={"version": row.version},
        )
    else:
        assert_key_belongs_to_tenant(logo.storage_key, tenant_id)
        logo_bytes = (storage or get_object_storage()).get_object(key=logo.storage_key)
        row = extract_and_upsert_branding_for_logo(
            session,
            tenant_id=tenant_id,
            logo=logo,
            logo_bytes=logo_bytes,
            actor_user_id=user_id,
            force_auto=True,
        )

    session.refresh(row)
    resp = _to_branding_response(row)
    session.commit()
    invalidate_branding_cache(tenant_id, previous_version=prev_version)
    _write_branding_cache(resp)
    return resp


def preview_branding_palette(payload: PreviewBrandingRequest) -> PreviewBrandingResponse:
    """Stateless accessible palette preview without mutating tenant branding or cache."""
    primary = payload.primary_color
    secondary = payload.secondary_color or shift_hsl(primary, hue_delta=28.0, sat=0.58, light=0.42)
    accent = payload.accent_color or shift_hsl(primary, hue_delta=145.0, sat=0.72, light=0.46)
    light, dark = build_theme_palettes(primary, secondary, accent)
    return PreviewBrandingResponse(
        primary_color=light["primary_color"],
        secondary_color=light["secondary_color"],
        accent_color=light["accent_color"],
        theme_mode=payload.theme_mode,
        light_theme=light,
        dark_theme=dark,
        css_variables_light=palette_to_css_variables(light),
        css_variables_dark=palette_to_css_variables(dark),
    )


def get_workspace_logo_bytes(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    storage: ObjectStorageBackend | None = None,
) -> tuple[bytes, str]:
    resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    logo = session.execute(
        select(BusinessLogo).where(
            BusinessLogo.tenant_id == tenant_id,
            BusinessLogo.is_active.is_(True),
            BusinessLogo.scan_status == "clean",
        )
    ).scalar_one_or_none()
    if logo is None:
        raise AppError(
            code="LOGO_NOT_FOUND", message="No active workspace logo found.", status_code=404
        )
    assert_key_belongs_to_tenant(logo.storage_key, tenant_id)
    data = (storage or get_object_storage()).get_object(key=logo.storage_key)
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        action="branding.logo_viewed",
        resource_type="business_logo",
        resource_id=str(logo.id),
    )
    session.commit()
    return data, logo.mime_type


def replace_workspace_logo_and_rebrand(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    raw_bytes: bytes,
    raw_filename: str | None,
    crop: CropRegion | None = None,
    storage: ObjectStorageBackend | None = None,
    scanner: MalwareScanner | None = None,
) -> BrandingResponse:
    """Replace active workspace logo safely and re-extract dominant branding colors."""
    _, membership = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    _require_branding_admin(membership.membership_role)

    sanitized = validate_and_sanitize_logo(
        raw_bytes=raw_bytes, raw_filename=raw_filename, crop=crop, scanner=scanner
    )
    active_storage = storage or get_object_storage()
    key = build_logo_storage_key(tenant_id, sanitized.extension)
    active_storage.put_object(key=key, data=sanitized.data, content_type=sanitized.mime_type)

    old_logos = (
        session.execute(
            select(BusinessLogo).where(
                BusinessLogo.tenant_id == tenant_id,
                BusinessLogo.is_active.is_(True),
            )
        )
        .scalars()
        .all()
    )
    for old in old_logos:
        old.is_active = False
    session.flush()

    logo = BusinessLogo(
        tenant_id=tenant_id,
        storage_key=key,
        mime_type=sanitized.mime_type,
        file_size=sanitized.file_size,
        width=sanitized.width,
        height=sanitized.height,
        sha256_hex=sanitized.sha256_hex,
        scan_status="clean",
        uploaded_by=user_id,
        is_active=True,
    )
    session.add(logo)
    session.flush()

    existing = session.execute(
        select(TenantBranding).where(TenantBranding.tenant_id == tenant_id)
    ).scalar_one_or_none()
    prev_version = existing.version if existing is not None else None

    row = extract_and_upsert_branding_for_logo(
        session,
        tenant_id=tenant_id,
        logo=logo,
        logo_bytes=sanitized.data,
        actor_user_id=user_id,
        force_auto=False,
    )
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        action="logo.replaced",
        resource_type="business_logo",
        resource_id=str(logo.id),
        metadata={"width": logo.width, "height": logo.height, "mime_type": logo.mime_type},
    )
    session.refresh(row)
    resp = _to_branding_response(row)
    session.commit()
    invalidate_branding_cache(tenant_id, previous_version=prev_version)
    _write_branding_cache(resp)
    return resp
