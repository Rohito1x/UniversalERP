"""Safe logo dominant-color extraction and WCAG-accessible dynamic theme generator."""

from __future__ import annotations

import colorsys
import io
import re
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 16_000_000

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

DEFAULT_PRIMARY = "#0F4C5C"
DEFAULT_SECONDARY = "#1D6F8A"
DEFAULT_ACCENT = "#D97706"

_SUCCESS_LIGHT = "#15803D"
_WARNING_LIGHT = "#B45309"
_ERROR_LIGHT = "#B91C1C"

_SUCCESS_DARK = "#4ADE80"
_WARNING_DARK = "#FBBF24"
_ERROR_DARK = "#F87171"


@dataclass(frozen=True, slots=True)
class ExtractedPalette:
    primary_color: str
    secondary_color: str
    accent_color: str
    dominant_swatches: list[str]
    fallback_used: bool
    analyzed_pixels: int
    chromatic_pixels: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "primary_color": self.primary_color,
            "secondary_color": self.secondary_color,
            "accent_color": self.accent_color,
            "dominant_swatches": self.dominant_swatches,
            "fallback_used": self.fallback_used,
            "analyzed_pixels": self.analyzed_pixels,
            "chromatic_pixels": self.chromatic_pixels,
        }


def normalize_hex_color(value: str) -> str:
    """Validate strict #RRGGBB hex string and return uppercase form."""
    cleaned = value.strip()
    if not HEX_COLOR_RE.match(cleaned):
        raise ValueError(f"Invalid hex color '{value}'. Expected format #RRGGBB.")
    return cleaned.upper()


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    norm = normalize_hex_color(hex_color)
    return int(norm[1:3], 16), int(norm[3:5], 16), int(norm[5:7], 16)


def rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, round(r)))
    gi = max(0, min(255, round(g)))
    bi = max(0, min(255, round(b)))
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def _linearize_channel(c: int) -> float:
    s = c / 255.0
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    return (
        0.2126 * _linearize_channel(r)
        + 0.7152 * _linearize_channel(g)
        + 0.0722 * _linearize_channel(b)
    )


def contrast_ratio(hex_a: str, hex_b: str) -> float:
    la = relative_luminance(hex_a)
    lb = relative_luminance(hex_b)
    lighter, darker = (la, lb) if la >= lb else (lb, la)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def mix_hex(hex_a: str, hex_b: str, weight_b: float) -> str:
    w = max(0.0, min(1.0, weight_b))
    ra, ga, ba = hex_to_rgb(hex_a)
    rb, gb, bb = hex_to_rgb(hex_b)
    return rgb_to_hex(
        ra * (1.0 - w) + rb * w,
        ga * (1.0 - w) + gb * w,
        ba * (1.0 - w) + bb * w,
    )


def shift_hsl(
    hex_color: str, *, hue_delta: float = 0.0, sat: float | None = None, light: float | None = None
) -> str:
    r, g, b = hex_to_rgb(hex_color)
    h, l_val, s_val = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    h_new = (h + hue_delta / 360.0) % 1.0
    s_new = max(0.0, min(1.0, s_val if sat is None else sat))
    l_new = max(0.0, min(1.0, l_val if light is None else light))
    rn, gn, bn = colorsys.hls_to_rgb(h_new, l_new, s_new)
    return rgb_to_hex(rn * 255.0, gn * 255.0, bn * 255.0)


def pick_accessible_text(
    background_hex: str,
    *,
    preferred_dark: str = "#0F172A",
    preferred_light: str = "#F8FAFC",
) -> str:
    dark_ratio = contrast_ratio(preferred_dark, background_hex)
    light_ratio = contrast_ratio(preferred_light, background_hex)
    if dark_ratio >= 4.5 and dark_ratio >= light_ratio:
        return preferred_dark
    if light_ratio >= 4.5:
        return preferred_light
    # Guaranteed fallback against pure white / black if tinted text falls short
    white_ratio = contrast_ratio("#FFFFFF", background_hex)
    black_ratio = contrast_ratio("#000000", background_hex)
    return "#FFFFFF" if white_ratio >= black_ratio else "#000000"


def ensure_contrast(fg_hex: str, bg_hex: str, *, min_ratio: float = 4.5) -> str:
    """Adjust foreground lightness until WCAG contrast against ``bg_hex`` meets ``min_ratio``."""
    fg = normalize_hex_color(fg_hex)
    bg = normalize_hex_color(bg_hex)
    if contrast_ratio(fg, bg) >= min_ratio:
        return fg

    bg_lum = relative_luminance(bg)
    r, g, b = hex_to_rgb(fg)
    h, l_val, s_val = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    # Move away from background luminance: lighten on dark bg, darken on light bg.
    target_light = bg_lum < 0.35

    best = fg
    best_ratio = contrast_ratio(fg, bg)
    for step in range(1, 22):
        delta = step * 0.045
        cand_l = min(0.96, l_val + delta) if target_light else max(0.08, l_val - delta)
        rn, gn, bn = colorsys.hls_to_rgb(h, cand_l, max(0.15, min(0.85, s_val)))
        cand = rgb_to_hex(rn * 255.0, gn * 255.0, bn * 255.0)
        ratio = contrast_ratio(cand, bg)
        if ratio > best_ratio:
            best = cand
            best_ratio = ratio
        if ratio >= min_ratio:
            return cand

    fallback = "#FFFFFF" if target_light else "#000000"
    return fallback if contrast_ratio(fallback, bg) > best_ratio else best


def _hue_distance_deg(h1_deg: float, h2_deg: float) -> float:
    diff = abs(h1_deg - h2_deg) % 360.0
    return min(diff, 360.0 - diff)


def _refine_brand_color(hex_color: str, *, max_light: float = 0.56, min_light: float = 0.22) -> str:
    r, g, b = hex_to_rgb(hex_color)
    h, l_val, s_val = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    clamped_l = max(min_light, min(max_light, l_val))
    clamped_s = max(0.32, min(0.88, s_val))
    rn, gn, bn = colorsys.hls_to_rgb(h, clamped_l, clamped_s)
    return rgb_to_hex(rn * 255.0, gn * 255.0, bn * 255.0)


def extract_palette_from_image_bytes(image_bytes: bytes) -> ExtractedPalette:
    """Safely decode logo bytes and extract balanced primary, secondary, and accent colors.

    Filters out transparent regions, near-white/near-black backgrounds, and low-saturation
    neutral noise before scoring hue buckets. Falls back to a refined enterprise palette
    when a logo is monochrome or predominantly transparent.
    """
    if not image_bytes:
        raise ValueError("Logo image payload is empty.")

    try:
        with Image.open(io.BytesIO(image_bytes)) as raw_img:
            img: Image.Image = ImageOps.exif_transpose(raw_img)
            rgba = img.convert("RGBA")
            rgba.thumbnail((160, 160), Image.Resampling.LANCZOS)
            pixels = list(rgba.getdata())
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError("Uploaded logo could not be safely decoded as an image.") from exc

    buckets: dict[int, list[float]] = {}
    # Each bucket stores [weighted_sum, r_sum, g_sum, b_sum, count]
    analyzed = 0
    chromatic = 0

    for r, g, b, a in pixels:
        if a < 128:
            continue
        analyzed += 1

        # Reject large white or black backgrounds and near-gray noise.
        lum = 0.2126 * (r / 255.0) + 0.7152 * (g / 255.0) + 0.0722 * (b / 255.0)
        if lum > 0.91 or lum < 0.07:
            continue
        if r > 238 and g > 238 and b > 238:
            continue
        if r < 22 and g < 22 and b < 22:
            continue

        h, l_val, s_val = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
        if s_val < 0.14:
            continue
        # Deprioritize extreme highlights/shadows slightly.
        light_weight = 1.0 - min(0.65, abs(l_val - 0.45) * 1.1)
        weight = (0.35 + s_val) * light_weight

        chromatic += 1
        bucket_idx = int((h * 360.0) // 15.0) % 24
        entry = buckets.get(bucket_idx)
        if entry is None:
            buckets[bucket_idx] = [weight, r * weight, g * weight, b * weight, 1.0]
        else:
            entry[0] += weight
            entry[1] += r * weight
            entry[2] += g * weight
            entry[3] += b * weight
            entry[4] += 1.0

    # Fallback when logo is monochrome, pure white/black, or fully transparent.
    if not buckets or chromatic < max(8, int(analyzed * 0.005)):
        return ExtractedPalette(
            primary_color=DEFAULT_PRIMARY,
            secondary_color=DEFAULT_SECONDARY,
            accent_color=DEFAULT_ACCENT,
            dominant_swatches=[DEFAULT_PRIMARY, DEFAULT_SECONDARY, DEFAULT_ACCENT],
            fallback_used=True,
            analyzed_pixels=analyzed,
            chromatic_pixels=chromatic,
        )

    # Filter out single-pixel noise buckets relative to total chromatic weight.
    total_weight = sum(v[0] for v in buckets.values())
    ranked = sorted(
        (
            (b_idx, vals)
            for b_idx, vals in buckets.items()
            if vals[0] >= total_weight * 0.015 or vals[4] >= 3
        ),
        key=lambda item: item[1][0],
        reverse=True,
    )
    if not ranked:
        ranked = sorted(buckets.items(), key=lambda item: item[1][0], reverse=True)

    swatches: list[tuple[float, str]] = []
    for b_idx, vals in ranked[:8]:
        avg_r = vals[1] / vals[0]
        avg_g = vals[2] / vals[0]
        avg_b = vals[3] / vals[0]
        swatches.append((b_idx * 15.0 + 7.5, rgb_to_hex(avg_r, avg_g, avg_b)))

    primary_hue, raw_primary = swatches[0]
    primary = _refine_brand_color(raw_primary, max_light=0.52, min_light=0.22)

    secondary: str | None = None
    secondary_hue = primary_hue
    for h_deg, hex_val in swatches[1:]:
        if _hue_distance_deg(h_deg, primary_hue) >= 25.0:
            secondary = _refine_brand_color(hex_val, max_light=0.54, min_light=0.24)
            secondary_hue = h_deg
            break
    if secondary is None:
        secondary = shift_hsl(primary, hue_delta=28.0, sat=0.55, light=0.40)
        secondary_hue = (primary_hue + 28.0) % 360.0

    accent: str | None = None
    for h_deg, hex_val in swatches[1:]:
        if (
            _hue_distance_deg(h_deg, primary_hue) >= 55.0
            and _hue_distance_deg(h_deg, secondary_hue) >= 25.0
        ):
            accent = _refine_brand_color(hex_val, max_light=0.56, min_light=0.34)
            break
    if accent is None:
        accent = shift_hsl(primary, hue_delta=145.0, sat=0.72, light=0.46)

    dominant_list = [primary, secondary, accent]
    for _, hex_val in swatches:
        if hex_val not in dominant_list and len(dominant_list) < 5:
            dominant_list.append(hex_val)

    return ExtractedPalette(
        primary_color=primary,
        secondary_color=secondary,
        accent_color=accent,
        dominant_swatches=dominant_list,
        fallback_used=False,
        analyzed_pixels=analyzed,
        chromatic_pixels=chromatic,
    )


def build_theme_palettes(
    primary_color: str,
    secondary_color: str,
    accent_color: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build WCAG-verified light and dark enterprise dashboard theme palettes."""
    primary = normalize_hex_color(primary_color)
    secondary = normalize_hex_color(secondary_color)
    accent = normalize_hex_color(accent_color)

    # Light mode palette: crisp off-white canvas with brand-harmonized deep sidebar.
    light_bg = mix_hex("#F8FAFC", primary, 0.03)
    light_surface = "#FFFFFF"
    light_sidebar = mix_hex("#0F172A", primary, 0.28)
    light_header = "#FFFFFF"
    light_border = mix_hex("#CBD5E1", primary, 0.12)
    light_text = ensure_contrast("#0F172A", light_surface, min_ratio=4.5)
    light_muted = ensure_contrast("#475569", light_surface, min_ratio=4.5)
    light_btn_bg = primary
    light_btn_text = pick_accessible_text(light_btn_bg)
    light_sidebar_text = pick_accessible_text(light_sidebar)
    light_sidebar_muted = ensure_contrast(
        mix_hex(light_sidebar_text, light_sidebar, 0.28),
        light_sidebar,
        min_ratio=4.5,
    )
    light_header_text = pick_accessible_text(light_header)
    light_primary_on_surface = ensure_contrast(primary, light_surface, min_ratio=4.5)

    light_theme: dict[str, Any] = {
        "primary_color": primary,
        "primary_text_color": light_primary_on_surface,
        "secondary_color": secondary,
        "accent_color": accent,
        "background_color": light_bg,
        "surface_color": light_surface,
        "card_bg": light_surface,
        "sidebar_color": light_sidebar,
        "sidebar_text": light_sidebar_text,
        "sidebar_muted": light_sidebar_muted,
        "header_color": light_header,
        "header_text": light_header_text,
        "text_color": light_text,
        "muted_color": light_muted,
        "border_color": light_border,
        "success_color": _SUCCESS_LIGHT,
        "warning_color": _WARNING_LIGHT,
        "error_color": _ERROR_LIGHT,
        "button_bg": light_btn_bg,
        "button_text": light_btn_text,
        "chart_colors": [
            primary,
            secondary,
            accent,
            shift_hsl(primary, hue_delta=180.0, sat=0.58, light=0.45),
            shift_hsl(secondary, hue_delta=60.0, sat=0.55, light=0.42),
        ],
        "contrast_checks": {
            "text_on_bg": contrast_ratio(light_text, light_bg),
            "text_on_surface": contrast_ratio(light_text, light_surface),
            "muted_on_surface": contrast_ratio(light_muted, light_surface),
            "button_text_on_bg": contrast_ratio(light_btn_text, light_btn_bg),
            "sidebar_text_on_bg": contrast_ratio(light_sidebar_text, light_sidebar),
            "header_text_on_bg": contrast_ratio(light_header_text, light_header),
        },
    }

    # Dark mode palette: brand-tinted slate canvas with lifted accessible brand colors.
    dark_bg = mix_hex("#0B1117", primary, 0.08)
    dark_surface = mix_hex("#131C26", primary, 0.09)
    dark_sidebar = mix_hex("#070C12", primary, 0.14)
    dark_header = mix_hex("#0F1720", primary, 0.08)
    dark_border = mix_hex("#2A3644", primary, 0.15)
    dark_text = ensure_contrast("#F1F5F9", dark_surface, min_ratio=4.5)
    dark_muted = ensure_contrast("#94A3B8", dark_surface, min_ratio=4.5)

    dark_primary = ensure_contrast(
        shift_hsl(primary, light=0.60, sat=0.72), dark_surface, min_ratio=4.5
    )
    dark_secondary = ensure_contrast(
        shift_hsl(secondary, light=0.62, sat=0.62), dark_surface, min_ratio=4.5
    )
    dark_accent = ensure_contrast(
        shift_hsl(accent, light=0.62, sat=0.74), dark_surface, min_ratio=4.5
    )
    dark_btn_bg = shift_hsl(primary, light=0.50, sat=0.72)
    dark_btn_text = pick_accessible_text(dark_btn_bg)
    dark_sidebar_text = pick_accessible_text(dark_sidebar)
    dark_sidebar_muted = ensure_contrast(
        mix_hex(dark_sidebar_text, dark_sidebar, 0.30),
        dark_sidebar,
        min_ratio=4.5,
    )
    dark_header_text = pick_accessible_text(dark_header)

    dark_theme: dict[str, Any] = {
        "primary_color": dark_primary,
        "primary_text_color": dark_primary,
        "secondary_color": dark_secondary,
        "accent_color": dark_accent,
        "background_color": dark_bg,
        "surface_color": dark_surface,
        "card_bg": dark_surface,
        "sidebar_color": dark_sidebar,
        "sidebar_text": dark_sidebar_text,
        "sidebar_muted": dark_sidebar_muted,
        "header_color": dark_header,
        "header_text": dark_header_text,
        "text_color": dark_text,
        "muted_color": dark_muted,
        "border_color": dark_border,
        "success_color": _SUCCESS_DARK,
        "warning_color": _WARNING_DARK,
        "error_color": _ERROR_DARK,
        "button_bg": dark_btn_bg,
        "button_text": dark_btn_text,
        "chart_colors": [
            dark_primary,
            dark_secondary,
            dark_accent,
            shift_hsl(dark_primary, hue_delta=180.0, sat=0.62, light=0.62),
            shift_hsl(dark_secondary, hue_delta=60.0, sat=0.58, light=0.64),
        ],
        "contrast_checks": {
            "text_on_bg": contrast_ratio(dark_text, dark_bg),
            "text_on_surface": contrast_ratio(dark_text, dark_surface),
            "muted_on_surface": contrast_ratio(dark_muted, dark_surface),
            "button_text_on_bg": contrast_ratio(dark_btn_text, dark_btn_bg),
            "sidebar_text_on_bg": contrast_ratio(dark_sidebar_text, dark_sidebar),
            "header_text_on_bg": contrast_ratio(dark_header_text, dark_header),
        },
    }

    return light_theme, dark_theme
