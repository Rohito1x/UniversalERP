"use client";

import { useQuery } from "@tanstack/react-query";
import { BarChart3, Brain, Database, Download, RefreshCw, TrendingUp } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpOpenBlob, erpSend } from "@/services/erp-api";

type Tab = "executive" | "domains" | "warehouse" | "forecast" | "ai";

const TABS: Array<{ key: Tab; label: string }> = [
  { key: "executive", label: "Executive Dashboard" },
  { key: "domains", label: "Domain Analytics" },
  { key: "warehouse", label: "Data Warehouse & ETL" },
  { key: "forecast", label: "Forecasting" },
  { key: "ai", label: "AI Business Insights" },
];

export default function BiPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [tab, setTab] = useState<Tab>("executive");
  const [dataset, setDataset] = useState("financials");
  const [question, setQuestion] = useState("What were my total revenue and expenses?");
  const [aiReply, setAiReply] = useState<Record<string, unknown> | null>(null);
  const [forecast, setForecast] = useState<Record<string, unknown> | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const enabled = Boolean(accessToken && activeTenantId);
  const execQ = useQuery({
    queryKey: ["bi-exec", activeTenantId],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, "/api/v1/bi/analytics/executive"),
    enabled,
  });
  const domainQ = useQuery({
    queryKey: ["bi-domain", activeTenantId, dataset],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, `/api/v1/bi/analytics/${dataset}`),
    enabled: enabled && tab === "domains",
  });
  const etlQ = useQuery({
    queryKey: ["bi-etl", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; pipeline_key: string; status: string; rows_processed: number }>>(
        accessToken!,
        "/api/v1/bi/etl/runs",
      ),
    enabled: enabled && tab === "warehouse",
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to open Business Intelligence.</p>;
  }

  const cardStyle = {
    backgroundColor: "var(--brand-card, var(--tenant-surface))",
    borderColor: "var(--tenant-border)",
  };
  const inputCls = "rounded border px-3 py-2 text-xs";
  const inputStyle = { borderColor: "var(--tenant-border)", backgroundColor: "transparent" };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Business Intelligence &amp; Analytics</h1>
          <p className="text-xs opacity-75">
            Executive KPIs, authoritative ERP reconciliation, ETL warehouse, statistical forecasting &amp; safe AI insights.
          </p>
        </div>
        <button
          type="button"
          onClick={() => erpOpenBlob(accessToken, `/api/v1/bi/exports/${dataset}/csv`, `bi_${dataset}.csv`)}
          className="inline-flex items-center gap-1 rounded border px-3 py-1.5 text-xs"
          style={cardStyle}
        >
          <Download className="h-3.5 w-3.5" /> Export CSV
        </button>
      </div>

      {notice && (
        <div className={`rounded border px-3 py-2 text-xs ${notice.kind === "ok" ? "border-emerald-500/40 bg-emerald-500/10" : "border-red-500/40 bg-red-500/10"}`}>
          {notice.text}
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b pb-2" style={{ borderColor: "var(--tenant-border)" }}>
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setTab(t.key)}
            className={`rounded px-3 py-1.5 text-xs font-medium ${tab === t.key ? "bg-[var(--brand-primary,#2563eb)] text-white" : "opacity-80"}`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "executive" && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            { label: "Total Revenue", val: `NPR ${String(execQ.data?.total_revenue ?? "0.00")}`, icon: TrendingUp },
            { label: "Total Expenses", val: `NPR ${String(execQ.data?.total_expenses ?? "0.00")}`, icon: BarChart3 },
            { label: "Net Profit (Est.)", val: `NPR ${String(execQ.data?.net_profit_estimate ?? "0.00")}`, icon: TrendingUp },
            { label: "Inventory Value", val: `NPR ${String(execQ.data?.inventory_valuation ?? "0.00")}`, icon: Database },
            { label: "Total Customers", val: String(execQ.data?.total_customers ?? 0), icon: BarChart3 },
            { label: "Total Projects", val: String(execQ.data?.total_projects ?? 0), icon: BarChart3 },
            { label: "Cash Inflows", val: `NPR ${String(execQ.data?.cash_inflows ?? "0.00")}`, icon: TrendingUp },
            { label: "Outstanding AP", val: `NPR ${String(execQ.data?.outstanding_payables ?? "0.00")}`, icon: BarChart3 },
          ].map((k) => (
            <div key={k.label} className="rounded-lg border p-4" style={cardStyle}>
              <div className="flex items-center justify-between text-xs opacity-70">
                <span>{k.label}</span>
                <k.icon className="h-4 w-4" />
              </div>
              <div className="mt-2 text-lg font-semibold">{k.val}</div>
            </div>
          ))}
        </div>
      )}

      {tab === "domains" && (
        <div className="space-y-3 rounded-lg border p-4" style={cardStyle}>
          <select className={inputCls} style={inputStyle} value={dataset} onChange={(e) => setDataset(e.target.value)}>
            <option value="financials">Financials</option>
            <option value="sales">Sales</option>
            <option value="customers">Customers</option>
            <option value="inventory">Inventory</option>
            <option value="procurement">Procurement</option>
            <option value="hr">HR (Aggregated)</option>
            <option value="projects">Projects</option>
          </select>
          <pre className="overflow-x-auto text-xs opacity-85">{JSON.stringify(domainQ.data ?? {}, null, 2)}</pre>
        </div>
      )}

      {tab === "warehouse" && (
        <div className="space-y-3 rounded-lg border p-4" style={cardStyle}>
          <button
            type="button"
            onClick={async () => {
              setNotice(null);
              try {
                await erpSend(accessToken, "POST", "/api/v1/bi/etl/refresh");
                setNotice({ kind: "ok", text: "Warehouse ETL refreshed idempotently." });
                await etlQ.refetch();
              } catch (err) {
                setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "ETL failed." });
              }
            }}
            className="inline-flex items-center gap-1 rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh Warehouse Now
          </button>
          <div className="text-xs">
            {(etlQ.data ?? []).map((r) => (
              <div key={r.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span>{r.pipeline_key}</span>
                <span>{r.status} · {r.rows_processed} rows</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "forecast" && (
        <div className="space-y-3 rounded-lg border p-4" style={cardStyle}>
          <button
            type="button"
            onClick={async () => {
              setNotice(null);
              try {
                const res = await erpSend<Record<string, unknown>>(accessToken, "POST", "/api/v1/bi/forecast?metric_key=revenue&horizon=3");
                setForecast(res);
              } catch (err) {
                setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Forecast failed." });
              }
            }}
            className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
          >
            Run 3-Period Statistical Forecast
          </button>
          {forecast && <pre className="overflow-x-auto text-xs opacity-85">{JSON.stringify(forecast, null, 2)}</pre>}
        </div>
      )}

      {tab === "ai" && (
        <div className="space-y-3 rounded-lg border p-4" style={cardStyle}>
          <div className="flex items-center gap-2 text-xs font-semibold">
            <Brain className="h-4 w-4" /> Ask AI Business Insights (Read-Only, Prompt-Injection Protected)
          </div>
          <div className="flex flex-wrap gap-2">
            <input className={`${inputCls} flex-1`} style={inputStyle} value={question} onChange={(e) => setQuestion(e.target.value)} />
            <button
              type="button"
              onClick={async () => {
                setNotice(null);
                try {
                  const res = await erpSend<Record<string, unknown>>(accessToken, "POST", "/api/v1/bi/ai/ask", { question });
                  setAiReply(res);
                } catch (err) {
                  setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Query blocked." });
                }
              }}
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              Ask
            </button>
          </div>
          {aiReply && <pre className="overflow-x-auto text-xs opacity-85">{JSON.stringify(aiReply, null, 2)}</pre>}
        </div>
      )}
    </div>
  );
}
