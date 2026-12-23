"use client";

import { useQuery } from "@tanstack/react-query";
import { BarChart3, Download } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { erpGet, erpOpenBlob } from "@/services/erp-api";

type ReportKey = "trial-balance" | "profit-loss" | "balance-sheet" | "cash-flow" | "general-ledger" | "inventory-valuation";

const REPORT_TABS: Array<{ key: ReportKey; label: string }> = [
  { key: "trial-balance", label: "Trial Balance" },
  { key: "profit-loss", label: "Profit & Loss" },
  { key: "balance-sheet", label: "Balance Sheet" },
  { key: "cash-flow", label: "Cash Flow" },
  { key: "general-ledger", label: "General Ledger" },
  { key: "inventory-valuation", label: "Inventory Valuation" },
];

export default function ReportsPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [report, setReport] = useState<ReportKey>("trial-balance");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const params = new URLSearchParams();
  if (dateFrom && report !== "balance-sheet") params.set("date_from", dateFrom);
  if (dateTo) params.set(report === "balance-sheet" ? "as_of" : "date_to", dateTo);
  const qs = params.toString() ? `?${params.toString()}` : "";

  const repQ = useQuery({
    queryKey: ["report", activeTenantId, report, qs],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, `/api/v1/reports/${report}${qs}`),
    enabled: Boolean(accessToken && activeTenantId),
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to view financial reports.</p>;
  }

  const cardStyle = {
    backgroundColor: "var(--brand-card, var(--tenant-surface))",
    borderColor: "var(--tenant-border)",
  };

  const exportUrl = (fmt: "csv" | "xlsx" | "pdf") => {
    const p = new URLSearchParams(params);
    p.set("export", fmt);
    return `/api/v1/reports/${report}?${p.toString()}`;
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-2xl font-bold">
            <BarChart3 className="h-6 w-6" /> Financial Reports
          </h2>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
            Calculated strictly from posted double-entry journals and reconciled inventory balances.
          </p>
        </div>
        {report !== "inventory-valuation" ? (
          <div className="flex gap-2">
            {(["csv", "xlsx", "pdf"] as const).map((fmt) => (
              <button
                key={fmt}
                type="button"
                onClick={() => void erpOpenBlob(accessToken, exportUrl(fmt), `${report}.${fmt}`)}
                className="inline-flex items-center gap-1 rounded-lg border px-3 py-1.5 text-xs font-medium uppercase"
                style={cardStyle}
              >
                <Download className="h-3.5 w-3.5" /> {fmt}
              </button>
            ))}
          </div>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {REPORT_TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setReport(t.key)}
            className="rounded-lg border px-3 py-1.5 text-xs font-medium"
            style={{
              borderColor: report === t.key ? "var(--brand-primary, var(--tenant-primary))" : "var(--tenant-border)",
              backgroundColor: report === t.key ? "var(--brand-button-bg, var(--tenant-primary))" : "transparent",
              color: report === t.key ? "var(--brand-button-text, var(--tenant-primary-foreground))" : "var(--tenant-text)",
            }}
          >
            {t.label}
          </button>
        ))}
        <div className="ml-auto flex gap-2">
          <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="rounded border px-2 py-1 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
          <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="rounded border px-2 py-1 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        </div>
      </div>

      <div className="rounded-xl border p-4" style={cardStyle}>
        {repQ.isLoading ? (
          <p className="text-xs">Loading report...</p>
        ) : repQ.data ? (
          <pre className="max-h-[540px] overflow-auto text-xs leading-relaxed">
            {JSON.stringify(repQ.data, null, 2)}
          </pre>
        ) : (
          <p className="text-xs">No data available.</p>
        )}
      </div>
    </div>
  );
}
