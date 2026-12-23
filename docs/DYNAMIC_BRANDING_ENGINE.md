# Dynamic Branding Engine

The Universal ERP SaaS Dynamic Branding Engine automatically generates an isolated, WCAG-accessible light and dark dashboard theme from each tenant's uploaded business logo.

## Architecture

1. **Private Logo Ingestion**: Logos are validated, EXIF-stripped, re-encoded, and stored in private S3-compatible object storage (`tenants/{tenant_id}/branding/logo/{uuid}.{ext}`) during Phase 3 onboarding (`POST /api/v1/onboarding/logo`) or post-activation replacement (`POST /api/v1/branding/logo`).
2. **Safe Dominant-Color Extraction** (`backend/app/business/color_engine.py`):
   - Decodes bytes safely via Pillow with `Image.MAX_IMAGE_PIXELS = 16_000_000` decompression-bomb limit.
   - Applies `ImageOps.exif_transpose()` and resizes to a `160x160` RGBA thumbnail (`LANCZOS`).
   - Filters out transparent pixels (`alpha < 128`), near-white backgrounds (`lum > 0.91` or RGB > 238), near-black backgrounds (`lum < 0.07` or RGB < 22), and low-saturation neutral noise (`saturation < 0.14`).
   - Scores 24 hue buckets (15° bins) weighted by saturation and mid-lightness.
   - Selects primary, distinct secondary (≥ 25° hue distance), and distinct accent (≥ 55° from primary) colors, with harmonious HSL fallback shifts for monochrome-hue logos.
   - Falls back to enterprise teal-slate (`#0F4C5C`, `#1D6F8A`, `#D97706`) with `fallback_used: true` if an image is empty/fully transparent/monochrome.
3. **WCAG 2.1 Contrast Verification**:
   - Generates complete `light_theme` and `dark_theme` palettes including `primary_color`, `primary_text_color`, `secondary_color`, `accent_color`, `background_color`, `surface_color`, `card_bg`, `sidebar_color`, `sidebar_text`, `sidebar_muted`, `header_color`, `header_text`, `text_color`, `muted_color`, `border_color`, `success_color`, `warning_color`, `error_color`, `button_bg`, `button_text`, `chart_colors` (5 swatches), and `contrast_checks`.
   - `ensure_contrast()` iteratively adjusts foreground lightness until every text/background pair meets WCAG AA (`≥ 4.5:1`).
4. **Dynamic CSS Variable Injection**:
   - Exposes `--brand-*` custom properties and `--tenant-*` compatibility aliases.
   - Frontend `BrandingProvider` applies inline root variables dynamically when an active workspace loads, updates immediately for live preview (`/settings/branding`), and strips all injected properties on workspace switch or logout so branding never bleeds across tenants.
5. **Manual Customization & Reset**:
   - Owners/admins can override hex colors (`^#[0-9A-Fa-f]{6}$`) and default `theme_mode` (`light`, `dark`, `system`) via `PUT /api/v1/branding` (`theme_source = "manual"`).
   - Replacing a logo while `theme_source == "manual"` preserves custom overrides while updating `logo_id` and `extracted_palette`.
   - Calling `POST /api/v1/branding/regenerate` restores auto-extracted colors from the active business logo.
6. **Versioned Redis Cache**:
   - Cached per tenant at `erp:{env}:t:{tenant_id}:branding:latest_ver` and `erp:{env}:t:{tenant_id}:branding:v{version}` (TTL 300s).
   - Mutating branding increments `tenant_branding.version` and evicts old keys after commit.
   - Graceful fallback to PostgreSQL if Redis is temporarily unreachable.

## Flutter Android Compatibility

Mobile clients call `GET /api/v1/branding` with the session's Bearer JWT to obtain `light_theme`, `dark_theme`, `theme_mode`, `version`, and the authorized logo path (`/api/v1/branding/logo`). On tenant switch, Flutter discards in-memory theme state and refetches `/api/v1/branding` + `/api/v1/modules/active`.
