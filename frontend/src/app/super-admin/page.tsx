"use client";

import { useQuery } from "@tanstack/react-query";
import { Building2, Flag, KeyRound, ShieldAlert, TrendingUp } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpSend } from "@/services/erp-api";

type Tab = "overview" | "tenants" | "plans" | "flags" | "apikeys" | "audit";

const TABS: Array<{ key: Tab; label: string }> = [
  { key: "overview", label: "Dashboard & MRR" },
  { key: "tenants", label: "Tenants" },
  { key: "plans", label: "Subscription Plans" },
  { key: "flags", label: "Feature Flags" },
  { key: "apikeys", label: "API Keys" },
  { key: "audit", label: "Audit Logs" },
];

export default function SuperAdminPage() {
  const { accessToken } = useAuth();
  const [tab, setTab] = useState<Tab>("overview");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const [planCode, setPlanCode] = useState("starter");
  const [planName, setPlanName] = useState("Starter");
  const [planMonthly, setPlanMonthly] = useState("2500");
  const [flagKey, setFlagKey] = useState("ai_insights_beta");
  const [keyName, setKeyName] = useState("CI Integration");
  const [createdKey, setCreatedKey] = useState<string | null>(null);

  const enabled = Boolean(accessToken);

  const dashQ = useQuery({
    queryKey: ["sa-dash"],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, "/api/v1/super-admin/dashboard"),
    enabled,
  });
  const tenantsQ = useQuery({
    queryKey: ["sa-tenants"],
    queryFn: () =>
      erpGet<Array<{ id: string; tenant_name: string; tenant_slug: string; status: string; plan_tier: string }>>(
        accessToken!,
        "/api/v1/super-admin/tenants",
      ),
    enabled: enabled && tab === "tenants",
  });
  const plansQ = useQuery({
    queryKey: ["sa-plans"],
    queryFn: () =>
      erpGet<Array<{ id: string; code: string; name: string; monthly_price: string; annual_price: string }>>(
        accessToken!,
        "/api/v1/super-admin/plans",
      ),
    enabled: enabled && tab === "plans",
  });
  const flagsQ = useQuery({
    queryKey: ["sa-flags"],
    queryFn: () =>
      erpGet<Array<{ flag_key: string; is_enabled: boolean; rollout_percent: number }>>(
        accessToken!,
        "/api/v1/super-admin/feature-flags",
      ),
    enabled: enabled && tab === "flags",
  });
  const keysQ = useQuery({
    queryKey: ["sa-keys"],
    queryFn: () =>
      erpGet<Array<{ id: string; name: string; key_prefix: string; is_revoked: boolean }>>(
        accessToken!,
        "/api/v1/super-admin/api-keys",
      ),
    enabled: enabled && tab === "apikeys",
  });
  const auditQ = useQuery({
    queryKey: ["sa-audit"],
    queryFn: () =>
      erpGet<Array<{ action: string; target_type: string; target_id: string; reason: string | null; created_at: string }>>(
        accessToken!,
        "/api/v1/super-admin/audit-logs",
      ),
    enabled: enabled && tab === "audit",
  });

  if (!accessToken) {
    return <p className="text-sm">Platform Administrator authentication required.</p>;
  }

  const cardStyle = {
    backgroundColor: "var(--brand-card, var(--tenant-surface))",
    borderColor: "var(--tenant-border)",
  };
  const inputCls = "rounded border px-3 py-2 text-xs";
  const inputStyle = { borderColor: "var(--tenant-border)", backgroundColor: "transparent" };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Super Admin Control Center</h1>
        <p className="text-xs opacity-75">
          Isolated platform governance: tenants, SaaS billing/MRR, plans, feature flags, hashed API keys &amp; audit trail.
        </p>
      </div>

      {notice && (
        <div className={`rounded border px-3 py-2 text-xs ${notice.kind === "ok" ? "border-emerald-500/40 bg-emerald-500/10" : "border-red-500/40 bg-red-500/10"}`}>
          {notice.text}
        </div>
      )}

      {dashQ.isError && (
        <div className="flex items-center gap-2 rounded border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-700">
          <ShieldAlert className="h-4 w-4" /> Access denied — Platform Administrator privileges are required.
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

      {tab === "overview" && dashQ.data && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            { label: "Total Tenants", val: String(dashQ.data.total_tenants ?? 0), icon: Building2 },
            { label: "Active Tenants", val: String(dashQ.data.active_tenants ?? 0), icon: Building2 },
            { label: "MRR", val: `NPR ${String(dashQ.data.mrr ?? "0.00")}`, icon: TrendingUp },
            { label: "ARR", val: `NPR ${String(dashQ.data.arr ?? "0.00")}`, icon: TrendingUp },
            { label: "Collected Revenue", val: `NPR ${String(dashQ.data.total_collected_revenue ?? "0.00")}`, icon: TrendingUp },
            { label: "Outstanding Invoices", val: `NPR ${String(dashQ.data.outstanding_invoices ?? "0.00")}`, icon: ShieldAlert },
            { label: "Failed Payments", val: String(dashQ.data.failed_payments ?? 0), icon: ShieldAlert },
            { label: "Active Trials", val: String(dashQ.data.trial_subscriptions ?? 0), icon: Flag },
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

      {tab === "tenants" && (
        <div className="overflow-x-auto rounded-lg border" style={cardStyle}>
          <table className="w-full text-left text-xs">
            <thead className="border-b opacity-70" style={{ borderColor: "var(--tenant-border)" }}>
              <tr>
                <th className="p-2">Tenant</th>
                <th className="p-2">Slug</th>
                <th className="p-2">Plan</th>
                <th className="p-2">Status</th>
                <th className="p-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {(tenantsQ.data ?? []).map((t) => (
                <tr key={t.id} className="border-b last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                  <td className="p-2 font-medium">{t.tenant_name}</td>
                  <td className="p-2 font-mono">{t.tenant_slug}</td>
                  <td className="p-2">{t.plan_tier}</td>
                  <td className="p-2">{t.status}</td>
                  <td className="p-2 flex gap-2">
                    <button
                      type="button"
                      onClick={async () => {
                        await erpSend(accessToken, "POST", `/api/v1/super-admin/tenants/${t.id}/${t.status === "suspended" ? "activate" : "suspend"}`, { reason: "Admin review" });
                        await tenantsQ.refetch();
                      }}
                      className="rounded border px-2 py-1 text-[11px]"
                      style={inputStyle}
                    >
                      {t.status === "suspended" ? "Activate" : "Suspend"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "plans" && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 rounded-lg border p-4" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="Code" value={planCode} onChange={(e) => setPlanCode(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="Name" value={planName} onChange={(e) => setPlanName(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="Monthly NPR" value={planMonthly} onChange={(e) => setPlanMonthly(e.target.value)} />
            <button
              type="button"
              onClick={async () => {
                setNotice(null);
                try {
                  await erpSend(accessToken, "POST", "/api/v1/super-admin/plans", {
                    code: planCode,
                    name: planName,
                    monthly_price: planMonthly,
                    annual_price: String(Number(planMonthly) * 10),
                  });
                  setNotice({ kind: "ok", text: "Plan created." });
                  await plansQ.refetch();
                } catch (err) {
                  setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
                }
              }}
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              Add Plan
            </button>
          </div>
          <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
            {(plansQ.data ?? []).map((p) => (
              <div key={p.id} className="flex justify-between border-b py-2 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span><strong>{p.name}</strong> ({p.code})</span>
                <span>NPR {p.monthly_price}/mo · {p.annual_price}/yr</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "flags" && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 rounded-lg border p-4" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="flag_key" value={flagKey} onChange={(e) => setFlagKey(e.target.value)} />
            <button
              type="button"
              onClick={async () => {
                await erpSend(accessToken, "PUT", "/api/v1/super-admin/feature-flags", { flag_key: flagKey, is_enabled: true, rollout_percent: 100 });
                await flagsQ.refetch();
              }}
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              Enable Flag
            </button>
          </div>
          <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
            {(flagsQ.data ?? []).map((f) => (
              <div key={f.flag_key} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span className="font-mono">{f.flag_key}</span>
                <span>{f.is_enabled ? "ON" : "OFF"} ({f.rollout_percent}%)</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "apikeys" && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 rounded-lg border p-4" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="API key label" value={keyName} onChange={(e) => setKeyName(e.target.value)} />
            <button
              type="button"
              onClick={async () => {
                const res = await erpSend<{ api_key_shown_once: string }>(accessToken, "POST", "/api/v1/super-admin/api-keys", { name: keyName, scopes: ["read"] });
                setCreatedKey(res.api_key_shown_once);
                await keysQ.refetch();
              }}
              className="inline-flex items-center gap-1 rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              <KeyRound className="h-3.5 w-3.5" /> Generate Hashed Key
            </button>
          </div>
          {createdKey && (
            <div className="rounded border border-amber-500/40 bg-amber-500/10 p-3 text-xs">
              Copy now (shown ONCE, never stored in plaintext): <code className="font-mono font-semibold">{createdKey}</code>
            </div>
          )}
          <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
            {(keysQ.data ?? []).map((k) => (
              <div key={k.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span>{k.name} (<code className="font-mono">{k.key_prefix}...</code>)</span>
                <span>{k.is_revoked ? "Revoked" : "Active"}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "audit" && (
        <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
          {(auditQ.data ?? []).map((a, i) => (
            <div key={i} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
              <span><strong className="font-mono">{a.action}</strong> → {a.target_type}:{a.target_id}</span>
              <span className="opacity-70">{a.reason || ""}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
