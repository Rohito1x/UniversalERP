"use client";

import { Check, Layers, Plus, RefreshCw, ShieldAlert, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import {
  apiAdminCreatePlatform,
  apiAdminGetPlatformModules,
  apiAdminListChangeRequests,
  apiAdminListPlatformAuditLogs,
  apiAdminListPlatforms,
  apiAdminReviewChangeRequest,
  apiAdminUpdatePlatform,
} from "@/services/platform-api";
import type {
  PlatformAuditLog,
  PlatformChangeRequest,
  PlatformModuleMapping,
  PlatformSummary,
} from "@/types/platform";

export default function AdminPlatformsPage() {
  const { user, accessToken } = useAuth();
  const [platforms, setPlatforms] = useState<PlatformSummary[]>([]);
  const [requests, setRequests] = useState<PlatformChangeRequest[]>([]);
  const [auditLogs, setAuditLogs] = useState<PlatformAuditLog[]>([]);
  const [selectedMods, setSelectedMods] = useState<PlatformModuleMapping[]>([]);
  const [selectedPlatform, setSelectedPlatform] = useState<PlatformSummary | null>(null);
  const [tab, setTab] = useState<"platforms" | "requests" | "audit">("platforms");
  const [newCode, setNewCode] = useState("");
  const [newName, setNewName] = useState("");
  const [newRoute, setNewRoute] = useState("/dashboard");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!accessToken || !user?.is_platform_admin) return;
    setErrorMsg(null);
    try {
      const [p, r, a] = await Promise.all([
        apiAdminListPlatforms(accessToken),
        apiAdminListChangeRequests(accessToken),
        apiAdminListPlatformAuditLogs(accessToken, 80),
      ]);
      setPlatforms(p);
      setRequests(r);
      setAuditLogs(a);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load platform registry.");
    }
  }, [accessToken, user?.is_platform_admin]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  if (!user?.is_platform_admin) {
    return (
      <div className="mx-auto my-12 max-w-lg rounded-xl border p-8 text-center">
        <ShieldAlert className="mx-auto h-10 w-10 text-red-500" />
        <h2 className="mt-3 text-lg font-bold">Super Admin Required</h2>
        <p className="mt-1 text-sm text-slate-500">
          Only platform administrators can manage the global industry platform registry.
        </p>
      </div>
    );
  }

  const handleToggleActive = async (p: PlatformSummary) => {
    if (!accessToken) return;
    try {
      await apiAdminUpdatePlatform(accessToken, p.id, { is_active: !p.is_active });
      setStatusMsg(`${p.platform_name} is now ${!p.is_active ? "active" : "disabled"}.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Update failed.");
    }
  };

  const handleInspectModules = async (p: PlatformSummary) => {
    if (!accessToken) return;
    setSelectedPlatform(p);
    try {
      const mods = await apiAdminGetPlatformModules(accessToken, p.id);
      setSelectedMods(mods.filter((m) => m.is_enabled));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load modules.");
    }
  };

  const handleCreate = async () => {
    if (!accessToken || !newCode.trim() || !newName.trim()) return;
    try {
      await apiAdminCreatePlatform(accessToken, {
        platform_code: newCode.trim().toLowerCase(),
        platform_name: newName.trim(),
        dashboard_route: newRoute.trim() || "/dashboard",
      });
      setNewCode("");
      setNewName("");
      setStatusMsg("New industry platform created.");
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Create failed.");
    }
  };

  const handleReview = async (id: string, decision: "approve" | "reject") => {
    if (!accessToken) return;
    try {
      await apiAdminReviewChangeRequest(accessToken, id, {
        decision,
        review_notes: `${decision}d via Super Admin Platform Manager`,
      });
      setStatusMsg(`Change request ${decision}d.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Review failed.");
    }
  };

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Industry Platform Registry</h1>
          <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
            Manage all 20+ industry ERP platforms, module mappings, migration requests, and access
            audit logs.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold"
          style={{ borderColor: "var(--tenant-border)" }}
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      </div>

      {errorMsg ? (
        <div className="rounded-lg border border-red-300 bg-red-50 px-4 py-2 text-sm text-red-700">
          {errorMsg}
        </div>
      ) : null}
      {statusMsg ? (
        <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-2 text-sm text-emerald-700">
          {statusMsg}
        </div>
      ) : null}

      <div className="flex gap-2 border-b pb-2" style={{ borderColor: "var(--tenant-border)" }}>
        {(
          [
            ["platforms", `Platforms (${platforms.length})`],
            ["requests", `Change Requests (${requests.length})`],
            ["audit", `Access Audit Logs (${auditLogs.length})`],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
              tab === key ? "bg-blue-600 text-white" : "hover:bg-slate-100"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "platforms" ? (
        <div className="space-y-4">
          <div
            className="flex flex-wrap items-end gap-3 rounded-xl border p-4"
            style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
          >
            <div>
              <label className="mb-1 block text-xs font-medium">Platform Code</label>
              <input
                value={newCode}
                onChange={(e) => setNewCode(e.target.value)}
                placeholder="e.g. salon_erp"
                className="rounded-lg border px-3 py-1.5 text-sm"
                style={{ borderColor: "var(--tenant-border)" }}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Display Name</label>
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Salon ERP"
                className="rounded-lg border px-3 py-1.5 text-sm"
                style={{ borderColor: "var(--tenant-border)" }}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Dashboard Route</label>
              <input
                value={newRoute}
                onChange={(e) => setNewRoute(e.target.value)}
                className="rounded-lg border px-3 py-1.5 text-sm"
                style={{ borderColor: "var(--tenant-border)" }}
              />
            </div>
            <button
              type="button"
              onClick={() => void handleCreate()}
              className="inline-flex items-center gap-1 rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white"
            >
              <Plus className="h-4 w-4" /> Add Platform
            </button>
          </div>

          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {platforms.map((p) => (
              <div
                key={p.id}
                className="flex flex-col justify-between gap-3 rounded-xl border p-4"
                style={{
                  backgroundColor: "var(--tenant-surface)",
                  borderColor: "var(--tenant-border)",
                }}
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="font-semibold">{p.platform_name}</h3>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        p.is_active
                          ? "bg-emerald-100 text-emerald-700"
                          : "bg-red-100 text-red-700"
                      }`}
                    >
                      {p.is_active ? "Active" : "Disabled"}
                    </span>
                  </div>
                  <p className="font-mono text-[11px]" style={{ color: "var(--tenant-text-muted)" }}>
                    {p.platform_code} → {p.dashboard_route}
                  </p>
                  <p className="mt-1 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
                    {p.description}
                  </p>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => void handleInspectModules(p)}
                    className="inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-medium"
                    style={{ borderColor: "var(--tenant-border)" }}
                  >
                    <Layers className="h-3 w-3" /> Modules
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleToggleActive(p)}
                    className="rounded-md border px-2.5 py-1 text-xs font-medium"
                    style={{ borderColor: "var(--tenant-border)" }}
                  >
                    {p.is_active ? "Disable" : "Activate"}
                  </button>
                </div>
              </div>
            ))}
          </div>

          {selectedPlatform ? (
            <div
              className="rounded-xl border p-4"
              style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
            >
              <div className="mb-2 flex items-center justify-between">
                <h4 className="font-semibold">
                  Enabled Modules for {selectedPlatform.platform_name} ({selectedMods.length})
                </h4>
                <button
                  type="button"
                  onClick={() => setSelectedPlatform(null)}
                  className="text-xs underline"
                >
                  Close
                </button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {selectedMods.map((m) => (
                  <span
                    key={m.module_id}
                    className="rounded-md border px-2 py-0.5 font-mono text-[11px]"
                    style={{ borderColor: "var(--tenant-border)" }}
                  >
                    {m.module_key}
                    {m.is_shared ? " (shared)" : ""}
                  </span>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      {tab === "requests" ? (
        <div
          className="overflow-x-auto rounded-xl border p-4"
          style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
        >
          <table className="w-full text-left text-xs">
            <thead className="border-b" style={{ borderColor: "var(--tenant-border)" }}>
              <tr>
                <th className="py-2 pr-3">Transition</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">Reason</th>
                <th className="py-2 pr-3">Action</th>
              </tr>
            </thead>
            <tbody>
              {requests.map((r) => (
                <tr key={r.id} className="border-b" style={{ borderColor: "var(--tenant-border)" }}>
                  <td className="py-2 pr-3 font-mono">
                    {r.current_platform_code} → {r.target_platform_code}
                  </td>
                  <td className="py-2 pr-3 capitalize">{r.status}</td>
                  <td className="py-2 pr-3">{r.reason}</td>
                  <td className="py-2 pr-3">
                    {r.status === "pending" ? (
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => void handleReview(r.id, "approve")}
                          className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2 py-1 text-white"
                        >
                          <Check className="h-3 w-3" /> Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleReview(r.id, "reject")}
                          className="inline-flex items-center gap-1 rounded bg-red-600 px-2 py-1 text-white"
                        >
                          <X className="h-3 w-3" /> Reject
                        </button>
                      </div>
                    ) : (
                      <span className="text-slate-400">Reviewed</span>
                    )}
                  </td>
                </tr>
              ))}
              {requests.length === 0 ? (
                <tr>
                  <td colSpan={4} className="py-6 text-center text-slate-400">
                    No platform migration requests yet.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      ) : null}

      {tab === "audit" ? (
        <div
          className="overflow-x-auto rounded-xl border p-4"
          style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
        >
          <table className="w-full text-left text-xs">
            <thead className="border-b" style={{ borderColor: "var(--tenant-border)" }}>
              <tr>
                <th className="py-2 pr-3">Time</th>
                <th className="py-2 pr-3">Action</th>
                <th className="py-2 pr-3">Outcome</th>
                <th className="py-2 pr-3">Reason</th>
              </tr>
            </thead>
            <tbody>
              {auditLogs.map((l) => (
                <tr key={l.id} className="border-b" style={{ borderColor: "var(--tenant-border)" }}>
                  <td className="py-2 pr-3 whitespace-nowrap">
                    {new Date(l.created_at).toLocaleString()}
                  </td>
                  <td className="py-2 pr-3 font-mono">{l.action}</td>
                  <td className="py-2 pr-3 capitalize">{l.outcome}</td>
                  <td className="py-2 pr-3">{l.reason ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
