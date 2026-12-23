"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Lock, Power, SlidersHorizontal } from "lucide-react";
import { useMemo, useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { useBranding } from "@/lib/branding-provider";
import { ApiRequestError } from "@/services/auth-api";
import {
  apiActivateModule,
  apiDeactivateModule,
  apiGetModuleConfig,
  apiListModules,
  apiUpdateModuleConfig,
} from "@/services/branding-api";
import type { ModuleCatalogItem } from "@/types/branding";

type FilterTab = "all" | "active" | "available" | "recommended";

export default function ModuleManagementPage() {
  const { accessToken, activeTenantId, tenants } = useAuth();
  const { refetchModules } = useBranding();

  const [tab, setTab] = useState<FilterTab>("all");
  const [search, setSearch] = useState("");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [confirmTarget, setConfirmTarget] = useState<{
    mod: ModuleCatalogItem;
    action: "activate" | "deactivate";
  } | null>(null);
  const [configTarget, setConfigTarget] = useState<{
    mod: ModuleCatalogItem;
    jsonText: string;
  } | null>(null);
  const [busy, setBusy] = useState(false);

  const currentTenant = tenants.find((t) => t.id === activeTenantId) ?? null;
  const canEdit =
    currentTenant?.membership_role === "owner" || currentTenant?.membership_role === "admin";

  const modulesQuery = useQuery({
    queryKey: ["modules-catalog", activeTenantId],
    queryFn: () => apiListModules(accessToken!),
    enabled: Boolean(accessToken && activeTenantId),
  });

  const filtered = useMemo(() => {
    const items = modulesQuery.data ?? [];
    const term = search.trim().toLowerCase();
    return items.filter((m) => {
      if (tab === "active" && m.tenant_status !== "active") return false;
      if (tab === "available" && m.tenant_status === "active") return false;
      if (tab === "recommended" && !m.is_recommended_for_industry) return false;
      if (!term) return true;
      return (
        m.module_name.toLowerCase().includes(term) ||
        m.module_key.toLowerCase().includes(term) ||
        m.category.toLowerCase().includes(term)
      );
    });
  }, [modulesQuery.data, tab, search]);

  if (!accessToken || !activeTenantId) {
    return (
      <div
        className="rounded-xl border p-6 text-sm"
        style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
      >
        Sign in and select an active workspace to manage ERP modules.
      </div>
    );
  }

  const executeAction = async () => {
    if (!confirmTarget) return;
    setBusy(true);
    setNotice(null);
    try {
      const res =
        confirmTarget.action === "activate"
          ? await apiActivateModule(accessToken, confirmTarget.mod.module_key)
          : await apiDeactivateModule(accessToken, confirmTarget.mod.module_key);
      const depNote =
        res.auto_activated_dependencies.length > 0
          ? ` Auto-activated dependencies: ${res.auto_activated_dependencies.join(", ")}.`
          : "";
      setNotice({ kind: "ok", text: `${res.message}${depNote}` });
      setConfirmTarget(null);
      await modulesQuery.refetch();
      await refetchModules();
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof ApiRequestError ? err.message : "Module operation failed.",
      });
      setConfirmTarget(null);
    } finally {
      setBusy(false);
    }
  };

  const openConfig = async (mod: ModuleCatalogItem) => {
    setNotice(null);
    try {
      const cfg = await apiGetModuleConfig(accessToken, mod.module_key);
      setConfigTarget({ mod, jsonText: JSON.stringify(cfg.configuration, null, 2) });
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof ApiRequestError ? err.message : "Failed to load configuration.",
      });
    }
  };

  const saveConfig = async () => {
    if (!configTarget) return;
    setBusy(true);
    setNotice(null);
    try {
      const parsed = JSON.parse(configTarget.jsonText) as Record<string, unknown>;
      await apiUpdateModuleConfig(accessToken, configTarget.mod.module_key, parsed);
      setNotice({ kind: "ok", text: `Saved configuration for ${configTarget.mod.module_name}.` });
      setConfigTarget(null);
    } catch (err) {
      setNotice({
        kind: "err",
        text:
          err instanceof ApiRequestError
            ? err.message
            : "Invalid JSON configuration or save error.",
      });
    } finally {
      setBusy(false);
    }
  };

  const activeDependentsFor = (mod: ModuleCatalogItem) =>
    (modulesQuery.data ?? [])
      .filter((m) => m.tenant_status === "active" && mod.dependents.includes(m.module_key))
      .map((m) => m.module_name);

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold">Workspace Module Management</h2>
        <p className="mt-1 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          Activate or deactivate industry modules safely. Required dependencies and subscription plan
          entitlements are enforced on the backend; deactivation preserves all historical data.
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

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap gap-2">
          {(["all", "active", "available", "recommended"] as FilterTab[]).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              className="rounded-lg border px-3 py-1.5 text-xs font-medium capitalize"
              style={{
                borderColor:
                  tab === t
                    ? "var(--brand-primary, var(--tenant-primary))"
                    : "var(--tenant-border)",
                backgroundColor:
                  tab === t ? "var(--brand-button-bg, var(--tenant-primary))" : "transparent",
                color:
                  tab === t
                    ? "var(--brand-button-text, var(--tenant-primary-foreground))"
                    : "var(--tenant-text)",
              }}
            >
              {t}
            </button>
          ))}
        </div>
        <input
          type="search"
          placeholder="Search modules..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="rounded-lg border px-3 py-1.5 text-xs sm:w-64"
          style={{
            borderColor: "var(--tenant-border)",
            backgroundColor: "var(--tenant-surface)",
            color: "var(--tenant-text)",
          }}
        />
      </div>

      {modulesQuery.isLoading ? (
        <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          Loading module registry...
        </p>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filtered.map((mod) => {
            const isActive = mod.tenant_status === "active";
            const activeDeps = activeDependentsFor(mod);
            return (
              <div
                key={mod.id}
                className="flex flex-col justify-between rounded-xl border p-5"
                style={{
                  backgroundColor: "var(--brand-card, var(--tenant-surface))",
                  borderColor: "var(--tenant-border)",
                }}
              >
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="font-semibold">{mod.module_name}</h3>
                      <p className="font-mono text-[11px]" style={{ color: "var(--tenant-text-muted)" }}>
                        {mod.module_key} · v{mod.version}
                      </p>
                    </div>
                    {isActive ? (
                      <span
                        className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium"
                        style={{
                          backgroundColor: "var(--status-ok-bg)",
                          color: "var(--status-ok)",
                        }}
                      >
                        <CheckCircle2 className="h-3 w-3" /> Active
                      </span>
                    ) : (
                      <span
                        className="rounded-full px-2 py-0.5 text-[11px] font-medium"
                        style={{ backgroundColor: "var(--tenant-surface-muted)" }}
                      >
                        Inactive
                      </span>
                    )}
                  </div>

                  <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
                    {mod.description}
                  </p>

                  <div className="flex flex-wrap gap-1.5 text-[11px]">
                    <span
                      className="rounded px-2 py-0.5 capitalize"
                      style={{ backgroundColor: "var(--tenant-surface-muted)" }}
                    >
                      {mod.category.replace("_", " ")}
                    </span>
                    <span
                      className="rounded px-2 py-0.5 capitalize"
                      style={{ backgroundColor: "var(--tenant-surface-muted)" }}
                    >
                      Plan: {mod.min_plan_tier}
                    </span>
                    {mod.is_core ? (
                      <span className="rounded bg-slate-500/15 px-2 py-0.5 font-medium">Core</span>
                    ) : null}
                    {mod.is_recommended_for_industry ? (
                      <span
                        className="rounded px-2 py-0.5 font-medium"
                        style={{
                          backgroundColor: "var(--brand-accent, var(--tenant-accent))",
                          color: "#FFFFFF",
                        }}
                      >
                        Recommended
                      </span>
                    ) : null}
                  </div>

                  {mod.dependencies.length > 0 ? (
                    <div className="pt-1 text-[11px]" style={{ color: "var(--tenant-text-muted)" }}>
                      Requires:{" "}
                      {mod.dependencies.map((d, idx) => (
                        <span key={d.module_key}>
                          {idx > 0 ? ", " : ""}
                          <span className={d.is_activated ? "font-medium text-emerald-600" : ""}>
                            {d.module_name}
                          </span>
                        </span>
                      ))}
                    </div>
                  ) : null}

                  {!mod.is_plan_eligible && !isActive ? (
                    <p
                      className="inline-flex items-center gap-1 text-[11px] font-medium"
                      style={{ color: "var(--status-warn)" }}
                    >
                      <Lock className="h-3 w-3" /> Upgrade to {mod.min_plan_tier} plan to activate
                    </p>
                  ) : null}

                  {isActive && activeDeps.length > 0 ? (
                    <p
                      className="inline-flex items-center gap-1 text-[11px]"
                      style={{ color: "var(--status-warn)" }}
                    >
                      <AlertTriangle className="h-3 w-3" /> Needed by: {activeDeps.join(", ")}
                    </p>
                  ) : null}
                </div>

                {canEdit ? (
                  <div className="mt-4 flex flex-wrap gap-2 border-t pt-3" style={{ borderColor: "var(--tenant-border)" }}>
                    {isActive ? (
                      <>
                        <button
                          type="button"
                          onClick={() => void openConfig(mod)}
                          className="inline-flex items-center gap-1 rounded-md border px-2.5 py-1.5 text-xs font-medium"
                          style={{ borderColor: "var(--tenant-border)" }}
                        >
                          <SlidersHorizontal className="h-3.5 w-3.5" /> Configure
                        </button>
                        {!mod.is_core ? (
                          <button
                            type="button"
                            onClick={() => setConfirmTarget({ mod, action: "deactivate" })}
                            className="inline-flex items-center gap-1 rounded-md border px-2.5 py-1.5 text-xs font-medium"
                            style={{ borderColor: "var(--status-error)", color: "var(--status-error)" }}
                          >
                            <Power className="h-3.5 w-3.5" /> Deactivate
                          </button>
                        ) : null}
                      </>
                    ) : (
                      <button
                        type="button"
                        disabled={!mod.is_plan_eligible}
                        onClick={() => setConfirmTarget({ mod, action: "activate" })}
                        className="inline-flex items-center gap-1 rounded-md px-3 py-1.5 text-xs font-medium disabled:opacity-50"
                        style={{
                          backgroundColor: "var(--brand-button-bg, var(--tenant-primary))",
                          color: "var(--brand-button-text, var(--tenant-primary-foreground))",
                        }}
                      >
                        <Power className="h-3.5 w-3.5" /> Activate
                      </button>
                    )}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}

      {/* Confirmation dialog */}
      {confirmTarget ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div
            className="w-full max-w-md space-y-4 rounded-xl border p-6 shadow-xl"
            style={{
              backgroundColor: "var(--tenant-surface)",
              borderColor: "var(--tenant-border)",
            }}
          >
            <h3 className="text-lg font-semibold capitalize">
              {confirmTarget.action} {confirmTarget.mod.module_name}?
            </h3>
            {confirmTarget.action === "activate" ? (
              <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
                Any inactive required dependencies permitted by your subscription plan will be
                activated automatically.
              </p>
            ) : (
              <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
                Historical records and module configuration JSON are preserved safely. If active
                modules depend on this module, deactivation will be blocked.
              </p>
            )}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmTarget(null)}
                className="rounded-lg border px-3.5 py-2 text-xs font-medium"
                style={{ borderColor: "var(--tenant-border)" }}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void executeAction()}
                className="rounded-lg px-4 py-2 text-xs font-medium"
                style={{
                  backgroundColor:
                    confirmTarget.action === "deactivate"
                      ? "var(--status-error)"
                      : "var(--brand-button-bg, var(--tenant-primary))",
                  color: "#FFFFFF",
                }}
              >
                Confirm {confirmTarget.action}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {/* Config editor dialog */}
      {configTarget ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div
            className="w-full max-w-lg space-y-4 rounded-xl border p-6 shadow-xl"
            style={{
              backgroundColor: "var(--tenant-surface)",
              borderColor: "var(--tenant-border)",
            }}
          >
            <h3 className="text-lg font-semibold">
              Configure {configTarget.mod.module_name}
            </h3>
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              Non-executable JSON settings validated strictly by backend schema rules.
            </p>
            <textarea
              rows={8}
              value={configTarget.jsonText}
              onChange={(e) => setConfigTarget({ ...configTarget, jsonText: e.target.value })}
              className="w-full rounded-lg border p-3 font-mono text-xs"
              style={{
                borderColor: "var(--tenant-border)",
                backgroundColor: "var(--tenant-surface-muted)",
                color: "var(--tenant-text)",
              }}
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfigTarget(null)}
                className="rounded-lg border px-3.5 py-2 text-xs font-medium"
                style={{ borderColor: "var(--tenant-border)" }}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void saveConfig()}
                className="rounded-lg px-4 py-2 text-xs font-medium"
                style={{
                  backgroundColor: "var(--brand-button-bg, var(--tenant-primary))",
                  color: "var(--brand-button-text, var(--tenant-primary-foreground))",
                }}
              >
                Save JSON Config
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
