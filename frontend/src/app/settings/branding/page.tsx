"use client";

import { CheckCircle2, Eye, RotateCcw, Save, Upload } from "lucide-react";
import { useEffect, useState, type ChangeEvent } from "react";

import { AuthBlobImage } from "@/components/auth/auth-blob-image";
import { useAuth } from "@/lib/auth-provider";
import { useBranding } from "@/lib/branding-provider";
import { useTheme } from "@/lib/theme-provider";
import { ApiRequestError } from "@/services/auth-api";
import {
  apiPreviewBranding,
  apiRegenerateBranding,
  apiReplaceBrandingLogo,
  apiUpdateBranding,
} from "@/services/branding-api";
import type { PreviewBrandingResponse, ThemeModePreference } from "@/types/branding";

const HEX_RE = /^#[0-9A-Fa-f]{6}$/;

export default function BrandingSettingsPage() {
  const { accessToken, activeTenantId, tenants } = useAuth();
  const { branding, refetchBranding, setPreviewVars } = useBranding();
  const { mode, setPreference } = useTheme();

  const [primary, setPrimary] = useState("#0F4C5C");
  const [secondary, setSecondary] = useState("#1D6F8A");
  const [accent, setAccent] = useState("#D97706");
  const [themePref, setThemePref] = useState<ThemeModePreference>("system");
  const [preview, setPreview] = useState<PreviewBrandingResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const currentTenant = tenants.find((t) => t.id === activeTenantId) ?? null;
  const canEdit =
    currentTenant?.membership_role === "owner" || currentTenant?.membership_role === "admin";

  useEffect(() => {
    if (!branding) return;
    setPrimary(branding.primary_color);
    setSecondary(branding.secondary_color);
    setAccent(branding.accent_color);
    setThemePref(branding.theme_mode);
    setPreview(null);
    setPreviewVars(null);
  }, [branding, setPreviewVars]);

  useEffect(() => {
    return () => {
      setPreviewVars(null);
    };
  }, [setPreviewVars]);

  if (!accessToken || !activeTenantId) {
    return (
      <div
        className="rounded-xl border p-6 text-sm"
        style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
      >
        Sign in and select an active workspace to customize branding.
      </div>
    );
  }

  const handlePreview = async () => {
    setNotice(null);
    if (!HEX_RE.test(primary) || !HEX_RE.test(secondary) || !HEX_RE.test(accent)) {
      setNotice({ kind: "err", text: "All colors must use 6-digit hex format (#RRGGBB)." });
      return;
    }
    setBusy(true);
    try {
      const res = await apiPreviewBranding(accessToken, {
        primary_color: primary,
        secondary_color: secondary,
        accent_color: accent,
        theme_mode: themePref,
      });
      setPreview(res);
      setPreviewVars(mode === "dark" ? res.css_variables_dark : res.css_variables_light);
      setNotice({
        kind: "ok",
        text: "Live preview active across your dashboard shell. Click Save to persist.",
      });
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof ApiRequestError ? err.message : "Failed to generate preview.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleSave = async () => {
    setNotice(null);
    if (!HEX_RE.test(primary) || !HEX_RE.test(secondary) || !HEX_RE.test(accent)) {
      setNotice({ kind: "err", text: "All colors must use 6-digit hex format (#RRGGBB)." });
      return;
    }
    setBusy(true);
    try {
      await apiUpdateBranding(accessToken, {
        primary_color: primary,
        secondary_color: secondary,
        accent_color: accent,
        theme_mode: themePref,
      });
      setPreference(themePref);
      setPreviewVars(null);
      setPreview(null);
      await refetchBranding();
      setNotice({ kind: "ok", text: "Workspace branding saved and cache invalidated." });
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof ApiRequestError ? err.message : "Failed to save branding.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleRegenerate = async () => {
    setNotice(null);
    setBusy(true);
    try {
      await apiRegenerateBranding(accessToken);
      setPreviewVars(null);
      setPreview(null);
      await refetchBranding();
      setNotice({
        kind: "ok",
        text: "Palette restored automatically from the active business logo.",
      });
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof ApiRequestError ? err.message : "Failed to regenerate palette.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleLogoUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setNotice(null);
    setBusy(true);
    try {
      await apiReplaceBrandingLogo(accessToken, file);
      setPreviewVars(null);
      await refetchBranding();
      setNotice({
        kind: "ok",
        text: "Logo replaced securely and dominant colors re-extracted.",
      });
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof ApiRequestError ? err.message : "Logo replacement failed.",
      });
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  };

  const activePalette = preview
    ? mode === "dark"
      ? preview.dark_theme
      : preview.light_theme
    : mode === "dark"
      ? branding?.dark_theme
      : branding?.light_theme;

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold">Dynamic Branding &amp; Theme Settings</h2>
        <p className="mt-1 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          Colors are automatically extracted from your private business logo using Pillow, checked
          for WCAG AA contrast, and applied dynamically via tenant-scoped CSS variables.
        </p>
      </div>

      {notice ? (
        <div
          role="status"
          className="rounded-lg border px-4 py-3 text-sm"
          style={{
            borderColor: notice.kind === "ok" ? "var(--status-ok)" : "var(--status-error)",
            backgroundColor:
              notice.kind === "ok" ? "var(--status-ok-bg)" : "var(--status-error-bg)",
          }}
        >
          {notice.text}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Logo card */}
        <section
          className="space-y-4 rounded-xl border p-6"
          style={{
            backgroundColor: "var(--brand-card, var(--tenant-surface))",
            borderColor: "var(--tenant-border)",
          }}
        >
          <h3 className="text-base font-semibold">Active Business Logo</h3>
          <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center">
            {branding?.logo_url ? (
              <AuthBlobImage
                url={`${branding.logo_url}?v=${branding.version}&t=${activeTenantId}`}
                accessToken={accessToken}
                alt="Active business logo"
                className="h-24 w-24 rounded-xl border bg-white object-contain p-2"
              />
            ) : (
              <div
                className="flex h-24 w-24 items-center justify-center rounded-xl border text-xs"
                style={{ borderColor: "var(--tenant-border)", color: "var(--tenant-text-muted)" }}
              >
                No logo uploaded
              </div>
            )}
            <div className="space-y-2">
              <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
                Source: <strong className="capitalize">{branding?.theme_source ?? "default"}</strong>{" "}
                · Theme version: <strong>v{branding?.version ?? 1}</strong>
              </p>
              {canEdit ? (
                <label
                  className="inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3.5 py-2 text-xs font-medium"
                  style={{ borderColor: "var(--tenant-border)" }}
                >
                  <Upload className="h-3.5 w-3.5" />
                  <span>Replace logo (PNG / JPEG)</span>
                  <input
                    type="file"
                    accept="image/png,image/jpeg"
                    className="hidden"
                    disabled={busy}
                    onChange={(e) => void handleLogoUpload(e)}
                  />
                </label>
              ) : (
                <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
                  Only workspace owners or admins can replace the logo or edit colors.
                </p>
              )}
            </div>
          </div>

          {branding?.extracted_palette?.dominant_swatches ? (
            <div className="space-y-2 border-t pt-4" style={{ borderColor: "var(--tenant-border)" }}>
              <p className="text-xs font-medium">Extracted Dominant Swatches</p>
              <div className="flex flex-wrap gap-2">
                {branding.extracted_palette.dominant_swatches.map((hex) => (
                  <button
                    key={hex}
                    type="button"
                    disabled={!canEdit}
                    onClick={() => setPrimary(hex)}
                    className="inline-flex items-center gap-2 rounded-md border px-2.5 py-1 text-xs"
                    style={{ borderColor: "var(--tenant-border)" }}
                    title="Use as primary color"
                  >
                    <span
                      className="h-4 w-4 rounded-sm border border-black/15"
                      style={{ backgroundColor: hex }}
                    />
                    <span className="font-mono">{hex}</span>
                  </button>
                ))}
              </div>
              {branding.extracted_palette.fallback_used ? (
                <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
                  Logo was monochrome or transparent — enterprise fallback palette applied.
                </p>
              ) : null}
            </div>
          ) : null}
        </section>

        {/* Manual customization card */}
        <section
          className="space-y-4 rounded-xl border p-6"
          style={{
            backgroundColor: "var(--brand-card, var(--tenant-surface))",
            borderColor: "var(--tenant-border)",
          }}
        >
          <h3 className="text-base font-semibold">Color Customization &amp; Theme Mode</h3>

          <div className="space-y-3">
            {[
              { label: "Primary Color", value: primary, onChange: setPrimary },
              { label: "Secondary Color", value: secondary, onChange: setSecondary },
              { label: "Accent Color", value: accent, onChange: setAccent },
            ].map((field) => (
              <div key={field.label} className="flex items-center justify-between gap-3">
                <label className="text-sm font-medium">{field.label}</label>
                <div className="flex items-center gap-2">
                  <input
                    type="color"
                    aria-label={`${field.label} picker`}
                    disabled={!canEdit}
                    value={HEX_RE.test(field.value) ? field.value : "#0F4C5C"}
                    onChange={(e) => field.onChange(e.target.value.toUpperCase())}
                    className="h-9 w-12 cursor-pointer rounded border p-0.5"
                    style={{ borderColor: "var(--tenant-border)" }}
                  />
                  <input
                    type="text"
                    aria-label={`${field.label} hex`}
                    disabled={!canEdit}
                    maxLength={7}
                    value={field.value}
                    onChange={(e) => field.onChange(e.target.value.toUpperCase())}
                    className="w-28 rounded-md border px-2.5 py-1.5 font-mono text-xs"
                    style={{
                      borderColor: "var(--tenant-border)",
                      backgroundColor: "var(--tenant-surface)",
                      color: "var(--tenant-text)",
                    }}
                  />
                </div>
              </div>
            ))}
          </div>

          <div className="space-y-2">
            <p className="text-sm font-medium">Workspace Default Theme Mode</p>
            <div className="grid grid-cols-3 gap-2">
              {(["light", "dark", "system"] as ThemeModePreference[]).map((opt) => (
                <button
                  key={opt}
                  type="button"
                  disabled={!canEdit}
                  onClick={() => {
                    setThemePref(opt);
                    setPreference(opt);
                  }}
                  className="rounded-lg border px-3 py-2 text-xs font-medium capitalize"
                  style={{
                    borderColor:
                      themePref === opt
                        ? "var(--brand-primary, var(--tenant-primary))"
                        : "var(--tenant-border)",
                    backgroundColor:
                      themePref === opt
                        ? "var(--brand-button-bg, var(--tenant-primary))"
                        : "transparent",
                    color:
                      themePref === opt
                        ? "var(--brand-button-text, var(--tenant-primary-foreground))"
                        : "var(--tenant-text)",
                  }}
                >
                  {opt}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap gap-2 pt-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handlePreview()}
              className="inline-flex items-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-medium"
              style={{ borderColor: "var(--tenant-border)" }}
            >
              <Eye className="h-3.5 w-3.5" />
              Preview Live
            </button>
            {canEdit ? (
              <>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSave()}
                  className="inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-medium"
                  style={{
                    backgroundColor: "var(--brand-button-bg, var(--tenant-primary))",
                    color: "var(--brand-button-text, var(--tenant-primary-foreground))",
                  }}
                >
                  <Save className="h-3.5 w-3.5" />
                  Save Changes
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleRegenerate()}
                  className="inline-flex items-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-medium"
                  style={{ borderColor: "var(--tenant-border)" }}
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Restore Auto-Generated
                </button>
              </>
            ) : null}
          </div>
        </section>
      </div>

      {/* Contrast verification panel */}
      {activePalette?.contrast_checks ? (
        <section
          className="rounded-xl border p-5"
          style={{
            backgroundColor: "var(--brand-card, var(--tenant-surface))",
            borderColor: "var(--tenant-border)",
          }}
        >
          <h3 className="text-sm font-semibold">WCAG 2.1 Accessibility Contrast Checks ({mode})</h3>
          <div className="mt-3 grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {Object.entries(activePalette.contrast_checks).map(([key, ratio]) => (
              <div
                key={key}
                className="rounded-lg border p-3 text-xs"
                style={{ borderColor: "var(--tenant-border)" }}
              >
                <p className="capitalize" style={{ color: "var(--tenant-text-muted)" }}>
                  {key.replaceAll("_", " ")}
                </p>
                <p className="mt-1 inline-flex items-center gap-1 text-base font-bold">
                  <CheckCircle2
                    className="h-4 w-4"
                    style={{
                      color: ratio >= 4.5 ? "var(--brand-success, #15803D)" : "#B45309",
                    }}
                  />
                  {ratio}:1
                </p>
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}
