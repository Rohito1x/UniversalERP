"""Unit tests for safe logo color extraction, WCAG contrast, and theme palette generation."""

from __future__ import annotations

import colorsys
import io

import pytest
from PIL import Image

from app.business.color_engine import (
    DEFAULT_PRIMARY,
    build_theme_palettes,
    contrast_ratio,
    extract_palette_from_image_bytes,
    hex_to_rgb,
    normalize_hex_color,
)


def _make_logo_png(
    fill_rgba: tuple[int, int, int, int],
    *,
    bg_rgba: tuple[int, int, int, int] = (255, 255, 255, 0),
    accent_rgba: tuple[int, int, int, int] | None = None,
    size: int = 120,
) -> bytes:
    img = Image.new("RGBA", (size, size), bg_rgba)
    for y in range(20, size - 20):
        for x in range(20, size - 20):
            img.putpixel((x, y), fill_rgba)
    if accent_rgba is not None:
        for y in range(size - 40, size - 20):
            for x in range(20, size - 40):
                img.putpixel((x, y), accent_rgba)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _hue_deg(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    h, _, _ = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    return h * 360.0


def test_blue_orange_green_logos_extract_matching_dominant_hues() -> None:
    blue_png = _make_logo_png((29, 78, 216, 255))
    orange_png = _make_logo_png((234, 88, 12, 255))
    green_png = _make_logo_png((22, 163, 74, 255))

    blue_pal = extract_palette_from_image_bytes(blue_png)
    orange_pal = extract_palette_from_image_bytes(orange_png)
    green_pal = extract_palette_from_image_bytes(green_png)

    assert not blue_pal.fallback_used
    assert not orange_pal.fallback_used
    assert not green_pal.fallback_used

    assert 195 <= _hue_deg(blue_pal.primary_color) <= 245
    assert 8 <= _hue_deg(orange_pal.primary_color) <= 40
    assert 115 <= _hue_deg(green_pal.primary_color) <= 165


def test_transparent_and_white_backgrounds_ignored() -> None:
    # 80% pure white background + small purple emblem should still extract purple, not white!
    img = Image.new("RGBA", (140, 140), (255, 255, 255, 255))
    for y in range(50, 90):
        for x in range(50, 90):
            img.putpixel((x, y), (124, 58, 237, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    pal = extract_palette_from_image_bytes(buf.getvalue())
    assert not pal.fallback_used
    assert 240 <= _hue_deg(pal.primary_color) <= 290


def test_fully_transparent_or_monochrome_logo_uses_fallback_palette() -> None:
    transparent_png = _make_logo_png((0, 0, 0, 0), bg_rgba=(0, 0, 0, 0))
    pal_t = extract_palette_from_image_bytes(transparent_png)
    assert pal_t.fallback_used
    assert pal_t.primary_color == DEFAULT_PRIMARY

    black_png = _make_logo_png((10, 10, 10, 255), bg_rgba=(250, 250, 250, 255))
    pal_b = extract_palette_from_image_bytes(black_png)
    assert pal_b.fallback_used
    assert pal_b.primary_color == DEFAULT_PRIMARY


def test_invalid_logo_bytes_rejected() -> None:
    with pytest.raises(ValueError):
        extract_palette_from_image_bytes(b"")
    with pytest.raises(ValueError):
        extract_palette_from_image_bytes(b"not-a-valid-image")


def test_hex_validation_and_wcag_contrast_guarantees() -> None:
    assert normalize_hex_color("#1d4ed8") == "#1D4ED8"
    with pytest.raises(ValueError):
        normalize_hex_color("blue")
    with pytest.raises(ValueError):
        normalize_hex_color("#12345")

    light, dark = build_theme_palettes("#F59E0B", "#1E40AF", "#10B981")
    for palette in (light, dark):
        assert contrast_ratio(palette["text_color"], palette["background_color"]) >= 4.5
        assert contrast_ratio(palette["text_color"], palette["surface_color"]) >= 4.5
        assert contrast_ratio(palette["muted_color"], palette["surface_color"]) >= 4.5
        assert contrast_ratio(palette["button_text"], palette["button_bg"]) >= 4.5
        assert contrast_ratio(palette["sidebar_text"], palette["sidebar_color"]) >= 4.5
        assert contrast_ratio(palette["header_text"], palette["header_color"]) >= 4.5
        assert len(palette["chart_colors"]) == 5
