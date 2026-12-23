"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, Palette, Puzzle } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { AuthBlobImage } from "@/components/auth/auth-blob-image";
import { useAuth } from "@/lib/auth-provider";
import { useBranding } from "@/lib/branding-provider";
import { useTheme } from "@/lib/theme-provider";
import { erpGet, type DashboardSummary } from "@/services/erp-api";

const DATE_PRESETS = [
  { id: "today", label: "Today" },
  { id: "yesterday", label: "Yesterday" },
  { id: "last_7_days", label: "Last 7 days" },
  { id: "last_30_days", label: "Last 30 days" },
  { id: "this_month", label: "This month" },
  { id: "previous_month", label: "Previous month" },
];

export default function DashboardPage() {
  const { user, accessToken, activeTenantId, tenants } = useAuth();
  const { branding, activeModules } = useBranding();
  const { mode } = useTheme();
  const [preset, setPreset] = useState("last_30_days");

  const currentTenant = tenants.find((t) => t.id === activeTenantId) ?? null;
  const enabled = Boolean(accessToken && activeTenantId);

  const summaryQ = useQuery({
    queryKey: ["dash-summary", activeTenantId, preset],
    queryFn: () =>
      erpGet<DashboardSummary>(accessToken!, `/api/v1/dashboard/summary?preset=${preset}`),
    enabled,
  });
  const salesQ = useQuery({
    queryKey: ["dash-sales", activeTenantId, preset],
    queryFn: () =>
      erpGet<{
        trend: Array<{ date: string; amount: number }>;
        top_products: Array<{ name: string; quantity: number; revenue: number }>;
      }>(accessToken!, `/api/v1/dashboard/sales?preset=${preset}`),
    enabled,
  });
  const purchasesQ = useQuery({
    queryKey: ["dash-purchases", activeTenantId, preset],
    queryFn: () =>
      erpGet<{ trend: Array<{ date: string; amount: number }> }>(
        accessToken!,
        `/api/v1/dashboard/purchases?preset=${preset}`,
      ),
    enabled,
  });
  const invQ = useQuery({
    queryKey: ["dash-inv", activeTenantId],
    queryFn: () =>
      erpGet<{ distribution: Array<{ category: string; value: number }> }>(
        accessToken!,
        "/api/v1/dashboard/inventory",
      ),
    enabled,
  });
  const expQ = useQuery({
    queryKey: ["dash-exp", activeTenantId, preset],
    queryFn: () =>
      erpGet<{
        by_category: Array<{ category: string; amount: number }>;
        trend: Array<{ date: string; amount: number }>;
      }>(accessToken!, `/api/v1/dashboard/expenses?preset=${preset}`),
    enabled,
  });

  if (!user || !accessToken) {
    return (
      <div
        className="mx-auto max-w-xl rounded-xl border p-8 text-center"
        style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
      >
        <h2 className="text-xl font-semibold">Sign in to access your ERP workspace</h2>
        <p className="mt-2 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          Every KPI and chart loads live tenant-scoped records from PostgreSQL.
        </p>
        <Link
          href="/auth"
          className="mt-5 inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium"
          style={{
            backgroundColor: "var(--brand-button-bg, var(--tenant-primary))",
            color: "var(--brand-button-text, var(--tenant-primary-foreground))",
          }}
        >
          Sign in <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    );
  }

  if (!activeTenantId || !currentTenant) {
    return (
      <div
        className="mx-auto max-w-xl rounded-xl border p-8"
        style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
      >
        <h2 className="text-xl font-semibold">No active workspace yet</h2>
        <p className="mt-2 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          Complete onboarding and administrator approval to activate your workspace.
        </p>
        <Link
          href="/onboarding"
          className="mt-4 inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium"
          style={{
            backgroundColor: "var(--brand-button-bg, var(--tenant-primary))",
            color: "var(--brand-button-text, var(--tenant-primary-foreground))",
          }}
        >
          Go to Onboarding
        </Link>
      </div>
    );
  }

  const palette = mode === "dark" ? branding?.dark_theme : branding?.light_theme;
  const chartColors = palette?.chart_colors ?? [
    "#0F4C5C",
    "#1D6F8A",
    "#D97706",
    "#15803D",
    "#7C3AED",
  ];
  const s = summaryQ.data;
  const cur = s?.currency ?? "NPR";

  return (
    <div className="space-y-6">
      {/* Header */}
      <section
        className="flex flex-col gap-4 rounded-xl border p-5 sm:flex-row sm:items-center sm:justify-between"
        style={{
          backgroundColor: "var(--brand-card, var(--tenant-surface))",
          borderColor: "var(--tenant-border)",
        }}
      >
        <div className="flex items-center gap-4">
          {branding?.logo_url ? (
            <AuthBlobImage
              url={`${branding.logo_url}?v=${branding.version}&t=${activeTenantId}`}
              accessToken={accessToken}
              alt={`${currentTenant.tenant_name} logo`}
              className="h-14 w-14 rounded-xl border bg-white object-contain p-1"
            />
          ) : null}
          <div>
            <h2 className="text-xl font-bold">{currentTenant.tenant_name}</h2>
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              Real-time Core ERP metrics ({s ? `${s.date_from} → ${s.date_to}` : "loading..."}) ·
              Plan: <span className="capitalize">{activeModules?.plan_tier ?? "free"}</span>
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Dashboard date filter"
            value={preset}
            onChange={(e) => setPreset(e.target.value)}
            className="rounded-lg border px-3 py-1.5 text-xs font-medium"
            style={{
              borderColor: "var(--tenant-border)",
              backgroundColor: "var(--tenant-surface)",
              color: "var(--tenant-text)",
            }}
          >
            {DATE_PRESETS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
          <Link
            href="/settings/branding"
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium"
            style={{ borderColor: "var(--tenant-border)" }}
          >
            <Palette className="h-3.5 w-3.5" /> Branding
          </Link>
          <Link
            href="/settings/modules"
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium"
            style={{ borderColor: "var(--tenant-border)" }}
          >
            <Puzzle className="h-3.5 w-3.5" /> Modules
          </Link>
        </div>
      </section>

      {/* KPI Cards */}
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Total Sales (Period)", value: s ? `${cur} ${s.total_sales}` : "…" },
          { label: "Today's Sales", value: s ? `${cur} ${s.todays_sales}` : "…" },
          { label: "Monthly Sales", value: s ? `${cur} ${s.monthly_sales}` : "…" },
          { label: "Total Purchases", value: s ? `${cur} ${s.total_purchases}` : "…" },
          {
            label: "Customer Receivables",
            value: s ? `${cur} ${s.outstanding_customer_balance}` : "…",
          },
          {
            label: "Supplier Payables",
            value: s ? `${cur} ${s.outstanding_supplier_balance}` : "…",
          },
          { label: "Total Expenses", value: s ? `${cur} ${s.total_expenses}` : "…" },
          { label: "Inventory Valuation", value: s ? `${cur} ${s.inventory_valuation}` : "…" },
        ].map((kpi) => (
          <div
            key={kpi.label}
            className="rounded-xl border p-4"
            style={{
              backgroundColor: "var(--brand-card, var(--tenant-surface))",
              borderColor: "var(--tenant-border)",
            }}
          >
            <p className="text-[11px] font-semibold uppercase" style={{ color: "var(--tenant-text-muted)" }}>
              {kpi.label}
            </p>
            <p className="mt-2 text-lg font-bold">{kpi.value}</p>
          </div>
        ))}
      </section>

      {/* Counts & alerts */}
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div
          className="rounded-xl border p-4 text-xs"
          style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
        >
          <p style={{ color: "var(--tenant-text-muted)" }}>Customers</p>
          <p className="mt-1 text-2xl font-bold">{s?.total_customers ?? 0}</p>
        </div>
        <div
          className="rounded-xl border p-4 text-xs"
          style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
        >
          <p style={{ color: "var(--tenant-text-muted)" }}>Suppliers</p>
          <p className="mt-1 text-2xl font-bold">{s?.total_suppliers ?? 0}</p>
        </div>
        <div
          className="rounded-xl border p-4 text-xs"
          style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
        >
          <p style={{ color: "var(--tenant-text-muted)" }}>Pending Orders</p>
          <p className="mt-1 text-2xl font-bold">{s?.pending_orders ?? 0}</p>
        </div>
        <Link
          href="/inventory"
          className="rounded-xl border p-4 text-xs"
          style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
        >
          <p className="inline-flex items-center gap-1" style={{ color: "var(--status-warn)" }}>
            <AlertTriangle className="h-3.5 w-3.5" /> Low Stock
          </p>
          <p className="mt-1 text-2xl font-bold">{s?.low_stock_count ?? 0}</p>
        </Link>
        <Link
          href="/inventory"
          className="rounded-xl border p-4 text-xs"
          style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
        >
          <p style={{ color: "var(--status-error)" }}>Out of Stock</p>
          <p className="mt-1 text-2xl font-bold">{s?.out_of_stock_count ?? 0}</p>
        </Link>
      </section>

      {/* Real Recharts visualizations */}
      <section className="grid gap-4 lg:grid-cols-2">
        <div
          className="rounded-xl border p-5"
          style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
        >
          <h3 className="mb-3 text-sm font-semibold">Sales Trend ({cur})</h3>
          {(salesQ.data?.trend?.length ?? 0) === 0 ? (
            <p className="py-12 text-center text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              No confirmed sales in the selected period.
            </p>
          ) : (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={salesQ.data?.trend ?? []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.25)" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="amount" fill={chartColors[0]} radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div
          className="rounded-xl border p-5"
          style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
        >
          <h3 className="mb-3 text-sm font-semibold">Purchase Trend ({cur})</h3>
          {(purchasesQ.data?.trend?.length ?? 0) === 0 ? (
            <p className="py-12 text-center text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              No purchases recorded in the selected period.
            </p>
          ) : (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={purchasesQ.data?.trend ?? []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.25)" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="amount" fill={chartColors[1]} radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div
          className="rounded-xl border p-5"
          style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
        >
          <h3 className="mb-3 text-sm font-semibold">Inventory Valuation by Category</h3>
          {(invQ.data?.distribution?.length ?? 0) === 0 ? (
            <p className="py-12 text-center text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              Add stock balances to see category distribution.
            </p>
          ) : (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={invQ.data?.distribution ?? []}
                    dataKey="value"
                    nameKey="category"
                    cx="50%"
                    cy="50%"
                    outerRadius={80}
                    label
                  >
                    {(invQ.data?.distribution ?? []).map((entry, idx) => (
                      <Cell key={entry.category} fill={chartColors[idx % chartColors.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div
          className="rounded-xl border p-5"
          style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
        >
          <h3 className="mb-3 text-sm font-semibold">Expenses by Category ({cur})</h3>
          {(expQ.data?.by_category?.length ?? 0) === 0 ? (
            <p className="py-12 text-center text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              No expenses recorded in the selected period.
            </p>
          ) : (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={expQ.data?.by_category ?? []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.25)" />
                  <XAxis dataKey="category" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="amount" fill={chartColors[2]} radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </section>

      {/* Recent transactions */}
      <section
        className="overflow-x-auto rounded-xl border p-5"
        style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
      >
        <h3 className="mb-3 text-sm font-semibold">Recent Sales Transactions</h3>
        {(s?.recent_transactions?.length ?? 0) === 0 ? (
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
            No sales transactions recorded yet. Create your first sale from{" "}
            <Link href="/sales" className="underline">
              Sales
            </Link>
            .
          </p>
        ) : (
          <table className="w-full min-w-[540px] text-left text-xs">
            <thead>
              <tr style={{ color: "var(--tenant-text-muted)" }}>
                <th className="pb-2">Document</th>
                <th className="pb-2">Type</th>
                <th className="pb-2">Date</th>
                <th className="pb-2">Amount</th>
                <th className="pb-2">Status</th>
              </tr>
            </thead>
            <tbody>
              {(s?.recent_transactions ?? []).map((tx) => (
                <tr key={tx.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                  <td className="py-2 font-mono font-semibold">{tx.number}</td>
                  <td className="py-2 capitalize">{tx.type.replace("_", " ")}</td>
                  <td className="py-2">{tx.date}</td>
                  <td className="py-2 font-semibold">
                    {cur} {tx.amount}
                  </td>
                  <td className="py-2 capitalize">{tx.status.replace("_", " ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
