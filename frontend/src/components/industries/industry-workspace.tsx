"use client";

import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { useAuth } from "@/lib/auth-provider";
import { erpGet } from "@/services/erp-api";

export interface IndustryWorkspaceProps {
  title: string;
  subtitle: string;
  dashboardEndpoint: string;
  listEndpoint: string;
  listTitle: string;
  disclaimer?: string;
}

export function IndustryWorkspace({
  title,
  subtitle,
  dashboardEndpoint,
  listEndpoint,
  listTitle,
  disclaimer,
}: IndustryWorkspaceProps) {
  const { accessToken, activeTenantId } = useAuth();
  const enabled = Boolean(accessToken && activeTenantId);

  const dashQ = useQuery({
    queryKey: ["ind-dash", activeTenantId, dashboardEndpoint],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, dashboardEndpoint),
    enabled,
  });
  const listQ = useQuery({
    queryKey: ["ind-list", activeTenantId, listEndpoint],
    queryFn: () => erpGet<Array<Record<string, unknown>>>(accessToken!, listEndpoint),
    enabled,
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to open {title}.</p>;
  }

  const cardStyle = {
    backgroundColor: "var(--brand-card, var(--tenant-surface))",
    borderColor: "var(--tenant-border)",
  };

  const rows = listQ.data ?? [];
  const firstRow = rows[0];
  const columns = firstRow ? Object.keys(firstRow).filter((k) => k !== "id") : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold">{title}</h2>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
            {subtitle}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void Promise.all([dashQ.refetch(), listQ.refetch()])}
          className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium"
          style={cardStyle}
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      </div>

      {disclaimer ? (
        <div
          className="rounded-lg border px-4 py-2.5 text-xs"
          style={{
            borderColor: "var(--tenant-border)",
            backgroundColor: "var(--tenant-surface-muted)",
          }}
        >
          {disclaimer}
        </div>
      ) : null}

      {dashQ.error ? (
        <div
          className="rounded-lg border px-4 py-2.5 text-sm"
          style={{ borderColor: "var(--status-error)", backgroundColor: "var(--status-error-bg)" }}
        >
          This module may not be activated for the current workspace or role.
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Object.entries(dashQ.data ?? {}).map(([k, v]) => (
            <div key={k} className="rounded-xl border p-4" style={cardStyle}>
              <p className="text-xs capitalize" style={{ color: "var(--tenant-text-muted)" }}>
                {k.replace(/_/g, " ")}
              </p>
              <p className="mt-1 text-xl font-bold">
                {Array.isArray(v) ? v.length : String(v ?? "—")}
              </p>
            </div>
          ))}
        </div>
      )}

      <section className="overflow-x-auto rounded-xl border" style={cardStyle}>
        <div className="border-b px-4 py-3 text-sm font-semibold" style={{ borderColor: "var(--tenant-border)" }}>
          {listTitle} ({rows.length})
        </div>
        {rows.length === 0 ? (
          <p className="p-4 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
            No records yet. Use the REST API or workspace controls to add records.
          </p>
        ) : (
          <table className="w-full min-w-[600px] text-left text-xs">
            <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
              <tr>
                {columns.map((c) => (
                  <th key={c} className="p-3 capitalize">
                    {c.replace(/_/g, " ")}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, idx) => (
                <tr key={String(r.id ?? idx)} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                  {columns.map((c) => (
                    <td key={c} className="p-3 font-mono">
                      {String(r[c] ?? "—")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
