"""Pydantic v2 schemas for dynamic tenant branding, theme preview, and palette responses."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

ThemeMode = Literal["light", "dark", "system"]
ThemeSource = Literal["auto", "manual", "default"]

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _validate_hex(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not _HEX_RE.match(cleaned):
        raise ValueError("Color must be a valid 6-digit hex code like #1D4ED8.")
    return cleaned.upper()


class ThemePaletteOut(BaseModel):
    primary_color: str
    primary_text_color: str
    secondary_color: str
    accent_color: str
    background_color: str
    surface_color: str
    card_bg: str
    sidebar_color: str
    sidebar_text: str
    sidebar_muted: str
    header_color: str
    header_text: str
    text_color: str
    muted_color: str
    border_color: str
    success_color: str
    warning_color: str
    error_color: str
    button_bg: str
    button_text: str
    chart_colors: list[str]
    contrast_checks: dict[str, float]


class BrandingResponse(BaseModel):
    tenant_id: uuid.UUID
    logo_id: uuid.UUID | None
    logo_url: str | None
    primary_color: str
    secondary_color: str
    accent_color: str
    background_color: str
    surface_color: str
    sidebar_color: str
    header_color: str
    text_color: str
    muted_color: str
    border_color: str
    light_theme: dict[str, Any]
    dark_theme: dict[str, Any]
    extracted_palette: dict[str, Any]
    css_variables_light: dict[str, str]
    css_variables_dark: dict[str, str]
    theme_mode: ThemeMode
    theme_source: ThemeSource
    version: int
    updated_at: datetime


class UpdateBrandingRequest(BaseModel):
    primary_color: str | None = Field(default=None, max_length=7)
    secondary_color: str | None = Field(default=None, max_length=7)
    accent_color: str | None = Field(default=None, max_length=7)
    theme_mode: ThemeMode | None = None

    @field_validator("primary_color", "secondary_color", "accent_color")
    @classmethod
    def check_hex(cls, v: str | None) -> str | None:
        return _validate_hex(v)


class PreviewBrandingRequest(BaseModel):
    primary_color: str = Field(..., max_length=7)
    secondary_color: str | None = Field(default=None, max_length=7)
    accent_color: str | None = Field(default=None, max_length=7)
    theme_mode: ThemeMode = "light"

    @field_validator("primary_color", "secondary_color", "accent_color")
    @classmethod
    def check_hex(cls, v: str | None) -> str | None:
        return _validate_hex(v)


class PreviewBrandingResponse(BaseModel):
    primary_color: str
    secondary_color: str
    accent_color: str
    theme_mode: ThemeMode
    light_theme: dict[str, Any]
    dark_theme: dict[str, Any]
    css_variables_light: dict[str, str]
    css_variables_dark: dict[str, str]
