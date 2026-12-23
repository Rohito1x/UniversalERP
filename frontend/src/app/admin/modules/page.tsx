"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus, ShieldAlert } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import {
  apiAdminCreateIndustry,
  apiAdminCreateModule,
  apiAdminListIndustries,
  apiAdminListModules,
  apiAdminUpdateModule,
} from "@/services/branding-api";
import type { PlanTier } from "@/types/branding";

export default function AdminModuleRegistryPage() {
  const { user, accessToken } = useAuth();
  const [tab, setTab] = useState<"modules" | "industries">("modules");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  // Create module form state
  const [modKey, setModKey] = useState("");
  const [modName, setModName] = useState("");
  const [modCategory, setModCategory] = useState("operations");
  const [modDesc, setModDesc] = useState("");
  const [modPlan, setModPlan] = useState<PlanTier>("free");
  const [modDep, setModDep] = useState("");

  // Create industry form state
  const [indKey, setIndKey] = useState("");
  const [indName, setIndName] = useState("");
  const [indDesc, setIndDesc] = useState("");
  const [indMods, setIndMods] = useState("");

  const modsQuery = useQuery({
    queryKey: ["admin-modules"],
    queryFn: () => apiAdminListModules(accessToken!),
    enabled: Boolean(accessToken && user?.is_platform_admin),
  });

  const indsQuery = useQuery({
    queryKey: ["admin-industries"],
    queryFn: () => apiAdminListIndustries(accessToken!),
    enabled: Boolean(accessToken && user?.is_platform_admin),
  });

  if (!user?.is_platform_admin || !accessToken) {
    return (
      <div
        className="flex items-center gap-3 rounded-xl border p-6 text-sm"
        style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
      >
        <ShieldAlert className="h-5 w-5" style={{ color: "var(--status-error)" }} />
        <span>Platform Super Admin authorization is required to manage global registries.</span>
      </div>
    );
  }

  const handleCreateModule = async () => {
    setBusy(true);
    setNotice(null);
    try {
      await apiAdminCreateModule(accessToken, {
        module_key: modKey.trim().toLowerCase(),
        module_name: modName.trim(),
        category: modCategory.trim().toLowerCase(),
        description: modDesc.trim(),
        version: "1.0.0",
        is_core: false,
        is_active: true,
        min_plan_tier: modPlan,
        route_path: `/modules/${modKey.trim().toLowerCase().replaceAll("_", "-")}`,
        nav_group: modCategory.trim(),
        dependencies: modDep
          .split(",")
          .map((s) => s.trim().toLowerCase())
          .filter(Boolean)
          .map((k) => ({ dependency_module_key: k, dependency_type: "required" as const })),
      });
      setModKey("");
      setModName("");
      setModDesc("");
      setModDep("");
      await modsQuery.refetch();
      setNotice({ kind: "ok", text: "Global module registered." });
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof ApiRequestError ? err.message : "Failed to create module.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleToggleModule = async (id: string, isActive: boolean) => {
    setBusy(true);
    setNotice(null);
    try {
      await apiAdminUpdateModule(accessToken, id, { is_active: !isActive });
      await modsQuery.refetch();
      setNotice({ kind: "ok", text: "Module availability updated." });
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof ApiRequestError ? err.message : "Update failed.",
      });
    } finally {
      setBusy(false);
    }
  };

  const handleCreateIndustry = async () => {
    setBusy(true);
    setNotice(null);
    try {
      await apiAdminCreateIndustry(accessToken, {
        industry_key: indKey.trim().toLowerCase(),
        industry_name: indName.trim(),
        description: indDesc.trim() || undefined,
        is_active: true,
        default_module_keys: indMods
          .split(",")
          .map((s) => s.trim().toLowerCase())
          .filter(Boolean),
      });
      setIndKey("");
      setIndName("");
      setIndDesc("");
      setIndMods("");
      await indsQuery.refetch();
      setNotice({ kind: "ok", text: "Industry created and mapped." });
    } catch (err) {
      setNotice({
        kind: "err",
        text: err instanceof ApiRequestError ? err.message : "Failed to create industry.",
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold">Super Admin — Module &amp; Industry Registry</h2>
        <p className="mt-1 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          Global catalog protected by PostgreSQL RLS (`app_is_platform_admin()`). Dependency
          cycles are rejected automatically before commit.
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

      <div className="flex gap-2">
        {(["modules", "industries"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className="rounded-lg border px-4 py-2 text-xs font-semibold capitalize"
            style={{
              borderColor: tab === t ? "var(--tenant-primary)" : "var(--tenant-border)",
              backgroundColor: tab === t ? "var(--tenant-primary)" : "transparent",
              color: tab === t ? "var(--tenant-primary-foreground)" : "var(--tenant-text)",
            }}
          >
            {t}
          </button>
        ))}
      </div>

      {tab === "modules" ? (
        <div className="space-y-6">
          <section
            className="grid gap-3 rounded-xl border p-5 sm:grid-cols-2 lg:grid-cols-3"
            style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
          >
            <input
              placeholder="module_key (snake_case)"
              value={modKey}
              onChange={(e) => setModKey(e.target.value)}
              className="rounded-md border px-3 py-2 text-xs"
              style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }}
            />
            <input
              placeholder="Display Name"
              value={modName}
              onChange={(e) => setModName(e.target.value)}
              className="rounded-md border px-3 py-2 text-xs"
              style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }}
            />
            <input
              placeholder="Category (e.g. retail)"
              value={modCategory}
              onChange={(e) => setModCategory(e.target.value)}
              className="rounded-md border px-3 py-2 text-xs"
              style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }}
            />
            <select
              value={modPlan}
              onChange={(e) => setModPlan(e.target.value as PlanTier)}
              className="rounded-md border px-3 py-2 text-xs"
              style={{
                borderColor: "var(--tenant-border)",
                backgroundColor: "var(--tenant-surface)",
              }}
            >
              {(["free", "starter", "professional", "enterprise", "custom"] as PlanTier[]).map(
                (p) => (
                  <option key={p} value={p}>
                    Min Plan: {p}
                  </option>
                ),
              )}
            </select>
            <input
              placeholder="Dependencies (comma module keys)"
              value={modDep}
              onChange={(e) => setModDep(e.target.value)}
              className="rounded-md border px-3 py-2 text-xs"
              style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }}
            />
            <input
              placeholder="Short description"
              value={modDesc}
              onChange={(e) => setModDesc(e.target.value)}
              className="rounded-md border px-3 py-2 text-xs"
              style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }}
            />
            <button
              type="button"
              disabled={busy || !modKey || !modName}
              onClick={() => void handleCreateModule()}
              className="inline-flex items-center justify-center gap-1.5 rounded-md px-4 py-2 text-xs font-semibold disabled:opacity-50 sm:col-span-2 lg:col-span-3"
              style={{
                backgroundColor: "var(--tenant-primary)",
                color: "var(--tenant-primary-foreground)",
              }}
            >
              <Plus className="h-3.5 w-3.5" /> Register Global Module
            </button>
          </section>

          <div
            className="overflow-x-auto rounded-xl border"
            style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
          >
            <table className="w-full min-w-[700px] text-left text-xs">
              <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
                <tr>
                  <th className="p-3 font-semibold">Module</th>
                  <th className="p-3 font-semibold">Category</th>
                  <th className="p-3 font-semibold">Min Plan</th>
                  <th className="p-3 font-semibold">Dependencies</th>
                  <th className="p-3 font-semibold">Active Tenants</th>
                  <th className="p-3 font-semibold">Action</th>
                </tr>
              </thead>
              <tbody>
                {(modsQuery.data ?? []).map((m) => (
                  <tr
                    key={m.id}
                    className="border-t"
                    style={{ borderColor: "var(--tenant-border)" }}
                  >
                    <td className="p-3">
                      <p className="font-semibold">{m.module_name}</p>
                      <p className="font-mono text-[11px]" style={{ color: "var(--tenant-text-muted)" }}>
                        {m.module_key}
                      </p>
                    </td>
                    <td className="p-3 capitalize">{m.category}</td>
                    <td className="p-3 capitalize">{m.min_plan_tier}</td>
                    <td className="p-3">
                      {m.dependencies.map((d) => d.module_key).join(", ") || "—"}
                    </td>
                    <td className="p-3 font-semibold">{m.active_tenant_count}</td>
                    <td className="p-3">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleToggleModule(m.id, m.is_active)}
                        className="rounded border px-2.5 py-1 text-[11px] font-medium"
                        style={{ borderColor: "var(--tenant-border)" }}
                      >
                        {m.is_active ? "Disable" : "Enable"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="space-y-6">
          <section
            className="grid gap-3 rounded-xl border p-5 sm:grid-cols-2"
            style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
          >
            <input
              placeholder="industry_key (snake_case)"
              value={indKey}
              onChange={(e) => setIndKey(e.target.value)}
              className="rounded-md border px-3 py-2 text-xs"
              style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }}
            />
            <input
              placeholder="Industry Name"
              value={indName}
              onChange={(e) => setIndName(e.target.value)}
              className="rounded-md border px-3 py-2 text-xs"
              style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }}
            />
            <input
              placeholder="Description"
              value={indDesc}
              onChange={(e) => setIndDesc(e.target.value)}
              className="rounded-md border px-3 py-2 text-xs"
              style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }}
            />
            <input
              placeholder="Default module keys (comma separated)"
              value={indMods}
              onChange={(e) => setIndMods(e.target.value)}
              className="rounded-md border px-3 py-2 text-xs"
              style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }}
            />
            <button
              type="button"
              disabled={busy || !indKey || !indName}
              onClick={() => void handleCreateIndustry()}
              className="inline-flex items-center justify-center gap-1.5 rounded-md px-4 py-2 text-xs font-semibold disabled:opacity-50 sm:col-span-2"
              style={{
                backgroundColor: "var(--tenant-primary)",
                color: "var(--tenant-primary-foreground)",
              }}
            >
              <Plus className="h-3.5 w-3.5" /> Create Industry Mapping
            </button>
          </section>

          <div className="grid gap-4 md:grid-cols-2">
            {(indsQuery.data ?? []).map((ind) => (
              <div
                key={ind.id}
                className="rounded-xl border p-5"
                style={{
                  backgroundColor: "var(--tenant-surface)",
                  borderColor: "var(--tenant-border)",
                }}
              >
                <p className="font-semibold">{ind.industry_name}</p>
                <p className="font-mono text-[11px]" style={{ color: "var(--tenant-text-muted)" }}>
                  {ind.industry_key}
                </p>
                <p className="mt-2 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
                  {ind.description || "No description"}
                </p>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {ind.default_module_keys.map((k) => (
                    <span
                      key={k}
                      className="rounded px-2 py-0.5 font-mono text-[11px]"
                      style={{ backgroundColor: "var(--tenant-surface-muted)" }}
                    >
                      {k}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
