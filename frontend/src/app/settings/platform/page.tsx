"use client";

import { AlertTriangle, CheckCircle2, Layers, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import {
  apiListPublicPlatforms,
  apiListTenantChangeRequests,
  apiPreviewPlatformChangeImpact,
  apiSubmitPlatformChangeRequest,
} from "@/services/platform-api";
import type {
  PlatformChangeImpact,
  PlatformChangeRequest,
  PlatformSummary,
} from "@/types/platform";

export default function TenantPlatformSettingsPage() {
  const { accessToken, platformContext } = useAuth();
  const [catalog, setCatalog] = useState<PlatformSummary[]>([]);
  const [requests, setRequests] = useState<PlatformChangeRequest[]>([]);
  const [targetId, setTargetId] = useState("");
  const [reason, setReason] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [impact, setImpact] = useState<PlatformChangeImpact | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const plats = await apiListPublicPlatforms();
      setCatalog(plats);
      if (accessToken) {
        const reqs = await apiListTenantChangeRequests(accessToken);
        setRequests(reqs);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load platform info.");
    }
  }, [accessToken]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handlePreview = async (id: string) => {
    setTargetId(id);
    setImpact(null);
    setConfirmed(false);
    if (!id || !accessToken) return;
    try {
      const res = await apiPreviewPlatformChangeImpact(accessToken, id);
      setImpact(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Unable to preview impact.");
    }
  };

  const handleSubmit = async () => {
    if (!accessToken || !targetId) return;
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await apiSubmitPlatformChangeRequest(accessToken, {
        target_platform_id: targetId,
        reason,
        owner_confirmed: confirmed,
      });
      setStatusMsg("Platform change request submitted for super-admin review.");
      setReason("");
      setConfirmed(false);
      setImpact(null);
      setTargetId("");
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Submission failed.");
    }
  };

  const otherPlatforms = catalog.filter((p) => p.id !== platformContext?.platform.id);

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Industry Platform Settings</h1>
        <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          View your workspace&apos;s primary platform binding, permitted modules, and controlled
          platform migration workflow.
        </p>
      </div>

      {platformContext ? (
        <div
          className="space-y-4 rounded-xl border p-6"
          style={{
            backgroundColor: "var(--tenant-surface)",
            borderColor: "var(--tenant-border)",
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-700">
                <ShieldCheck className="h-4 w-4" /> Active Primary Platform
              </div>
              <h2 className="mt-1 text-xl font-bold">{platformContext.platform.platform_name}</h2>
              <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
                {platformContext.platform.description}
              </p>
            </div>
            <span className="rounded-full border px-3 py-1 text-xs font-semibold">
              {platformContext.platform.platform_code}
            </span>
          </div>

          <div className="grid gap-3 sm:grid-cols-3 text-xs">
            <div className="rounded-lg border p-3" style={{ borderColor: "var(--tenant-border)" }}>
              <p style={{ color: "var(--tenant-text-muted)" }}>Permitted Modules</p>
              <p className="mt-1 text-lg font-bold">{platformContext.allowed_module_keys.length}</p>
            </div>
            <div className="rounded-lg border p-3" style={{ borderColor: "var(--tenant-border)" }}>
              <p style={{ color: "var(--tenant-text-muted)" }}>Active Modules</p>
              <p className="mt-1 text-lg font-bold">{platformContext.active_module_keys.length}</p>
            </div>
            <div className="rounded-lg border p-3" style={{ borderColor: "var(--tenant-border)" }}>
              <p style={{ color: "var(--tenant-text-muted)" }}>Dashboard Route</p>
              <p className="mt-1 font-mono font-semibold">
                {platformContext.platform.dashboard_route}
              </p>
            </div>
          </div>

          <div>
            <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider">
              <Layers className="h-3.5 w-3.5" /> Allowed Module Keys
            </p>
            <div className="flex flex-wrap gap-1.5">
              {platformContext.allowed_module_keys.map((mk) => (
                <span
                  key={mk}
                  className="rounded-md border px-2 py-0.5 font-mono text-[11px]"
                  style={{ borderColor: "var(--tenant-border)" }}
                >
                  {mk}
                </span>
              ))}
            </div>
          </div>
        </div>
      ) : null}

      <div
        className="space-y-4 rounded-xl border p-6"
        style={{
          backgroundColor: "var(--tenant-surface)",
          borderColor: "var(--tenant-border)",
        }}
      >
        <div>
          <h2 className="text-lg font-semibold">Request Platform Change</h2>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
            Changing your primary industry platform requires an impact preview, explicit owner
            confirmation, and super-admin approval. Existing business data is never deleted.
          </p>
        </div>

        {errorMsg ? (
          <div className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-700">
            {errorMsg}
          </div>
        ) : null}
        {statusMsg ? (
          <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
            <CheckCircle2 className="mr-1 inline h-4 w-4" />
            {statusMsg}
          </div>
        ) : null}

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-medium">Target Industry Platform</label>
            <select
              value={targetId}
              onChange={(e) => void handlePreview(e.target.value)}
              className="w-full rounded-lg border px-3 py-2 text-sm"
              style={{
                backgroundColor: "var(--tenant-surface)",
                borderColor: "var(--tenant-border)",
              }}
            >
              <option value="">Select target platform...</option>
              {otherPlatforms.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.platform_name} ({p.platform_code})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Business Reason</label>
            <input
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Explain why this business is migrating platforms"
              className="w-full rounded-lg border px-3 py-2 text-sm"
              style={{
                backgroundColor: "var(--tenant-surface)",
                borderColor: "var(--tenant-border)",
              }}
            />
          </div>
        </div>

        {impact ? (
          <div className="space-y-2 rounded-lg border border-amber-300 bg-amber-50 p-4 text-xs text-amber-900">
            <p className="flex items-center gap-1.5 font-semibold">
              <AlertTriangle className="h-4 w-4" /> Data-Impact Preview ({impact.current_platform_code}{" "}
              → {impact.target_platform_code})
            </p>
            <p>
              <strong>Preserved shared modules:</strong>{" "}
              {impact.preserved_shared_modules.length}
            </p>
            <p>
              <strong>Incompatible active modules (will be deactivated, data kept):</strong>{" "}
              {impact.incompatible_active_modules.join(", ") || "None"}
            </p>
            <p>
              <strong>Newly available modules:</strong>{" "}
              {impact.newly_available_modules.join(", ") || "None"}
            </p>
            <p className="italic">{impact.data_preservation_note}</p>
            <label className="flex items-center gap-2 pt-2 font-medium">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
              />
              I confirm I understand that incompatible modules will be deactivated while all
              historical records remain preserved.
            </label>
          </div>
        ) : null}

        <button
          type="button"
          disabled={!targetId || reason.trim().length < 5 || !confirmed}
          onClick={() => void handleSubmit()}
          className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
        >
          Submit Change Request
        </button>
      </div>

      {requests.length > 0 ? (
        <div
          className="rounded-xl border p-6"
          style={{
            backgroundColor: "var(--tenant-surface)",
            borderColor: "var(--tenant-border)",
          }}
        >
          <h3 className="mb-3 text-base font-semibold">Migration Request History</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b" style={{ borderColor: "var(--tenant-border)" }}>
                <tr>
                  <th className="py-2 pr-3">From → To</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Reason</th>
                  <th className="py-2">Submitted</th>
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
                    <td className="py-2">{new Date(r.created_at).toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </div>
  );
}
