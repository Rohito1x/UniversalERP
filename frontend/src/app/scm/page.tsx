"use client";

import { useQuery } from "@tanstack/react-query";
import { Boxes, ClipboardList, Download, Scale, Truck, Users } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpOpenBlob, erpSend } from "@/services/erp-api";

type Tab = "dashboard" | "procurement" | "warehouse" | "logistics" | "matching";

const TABS: Array<{ key: Tab; label: string }> = [
  { key: "dashboard", label: "Dashboard" },
  { key: "procurement", label: "Requisitions & RFQs" },
  { key: "warehouse", label: "Batches & Replenishment" },
  { key: "logistics", label: "Shipments & Logistics" },
  { key: "matching", label: "3-Way Match" },
];

export default function ScmPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [tab, setTab] = useState<Tab>("dashboard");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [origin, setOrigin] = useState("Birgunj");
  const [dest, setDest] = useState("Kathmandu");

  const enabled = Boolean(accessToken && activeTenantId);
  const dashQ = useQuery({
    queryKey: ["scm-dash", activeTenantId],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, "/api/v1/scm/dashboard"),
    enabled,
  });
  const reqsQ = useQuery({
    queryKey: ["scm-reqs", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; requisition_number: string; priority: string; estimated_total: string; status: string }>>(
        accessToken!,
        "/api/v1/scm/requisitions",
      ),
    enabled: enabled && tab === "procurement",
  });
  const rfqsQ = useQuery({
    queryKey: ["scm-rfqs", activeTenantId],
    queryFn: () => erpGet<Array<{ id: string; rfq_number: string; title: string; status: string }>>(accessToken!, "/api/v1/scm/rfqs"),
    enabled: enabled && tab === "procurement",
  });
  const batchesQ = useQuery({
    queryKey: ["scm-batches", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; batch_number: string; expiry_date: string | null; quantity_on_hand: string }>>(
        accessToken!,
        "/api/v1/scm/batches",
      ),
    enabled: enabled && tab === "warehouse",
  });
  const shipsQ = useQuery({
    queryKey: ["scm-ships", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; shipment_number: string; origin: string; destination: string; status: string; tracking_status: string }>>(
        accessToken!,
        "/api/v1/scm/shipments",
      ),
    enabled: enabled && tab === "logistics",
  });
  const matchQ = useQuery({
    queryKey: ["scm-match", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; po_total: string; invoice_total: string; match_status: string }>>(
        accessToken!,
        "/api/v1/scm/three-way-match",
      ),
    enabled: enabled && tab === "matching",
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to open Supply Chain Management.</p>;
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
          <h1 className="text-2xl font-semibold">Supply Chain &amp; Procurement</h1>
          <p className="text-xs opacity-75">
            Suppliers, RFQs, quality inspections, batches/expiry, landed costs, logistics &amp; 3-way invoice matching.
          </p>
        </div>
        <button
          type="button"
          onClick={() => erpOpenBlob(accessToken, "/api/v1/scm/reports/requisitions-export", "requisitions.csv")}
          className="inline-flex items-center gap-1 rounded border px-3 py-1.5 text-xs"
          style={cardStyle}
        >
          <Download className="h-3.5 w-3.5" /> Export Requisitions CSV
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

      {tab === "dashboard" && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            { label: "Total Suppliers", val: String(dashQ.data?.total_suppliers ?? 0), icon: Users },
            { label: "Pending Requisitions", val: String(dashQ.data?.pending_purchase_requests ?? 0), icon: ClipboardList },
            { label: "Inventory Value", val: `NPR ${String(dashQ.data?.total_inventory_value ?? "0.00")}`, icon: Boxes },
            { label: "Outstanding AP", val: `NPR ${String(dashQ.data?.outstanding_supplier_payments ?? "0.00")}`, icon: Scale },
            { label: "Pending POs", val: String(dashQ.data?.pending_purchase_orders ?? 0), icon: ClipboardList },
            { label: "Near-Expiry Batches", val: String(dashQ.data?.near_expiry_batches ?? 0), icon: Boxes },
            { label: "Active Shipments", val: String(dashQ.data?.active_shipments ?? 0), icon: Truck },
            { label: "Active Suppliers", val: String(dashQ.data?.active_suppliers ?? 0), icon: Users },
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

      {tab === "procurement" && (
        <div className="grid gap-4 md:grid-cols-2">
          <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
            <div className="mb-2 font-semibold">Purchase Requisitions</div>
            {(reqsQ.data ?? []).map((r) => (
              <div key={r.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span><strong className="font-mono">{r.requisition_number}</strong> · {r.priority}</span>
                <span>{r.estimated_total} ({r.status})</span>
              </div>
            ))}
          </div>
          <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
            <div className="mb-2 font-semibold">Open RFQs</div>
            {(rfqsQ.data ?? []).map((r) => (
              <div key={r.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span><strong className="font-mono">{r.rfq_number}</strong> — {r.title}</span>
                <span>{r.status}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "warehouse" && (
        <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
          <div className="mb-2 font-semibold">Inventory Batches &amp; Expiry</div>
          {(batchesQ.data ?? []).map((b) => (
            <div key={b.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
              <span className="font-mono">{b.batch_number}</span>
              <span>Qty: {b.quantity_on_hand} · Exp: {b.expiry_date || "N/A"}</span>
            </div>
          ))}
        </div>
      )}

      {tab === "logistics" && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 rounded-lg border p-3" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="Origin" value={origin} onChange={(e) => setOrigin(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="Destination" value={dest} onChange={(e) => setDest(e.target.value)} />
            <button
              type="button"
              onClick={async () => {
                setNotice(null);
                try {
                  await erpSend(accessToken, "POST", "/api/v1/scm/shipments", { origin, destination: dest });
                  setNotice({ kind: "ok", text: "Shipment created (tracking provider unconfigured)." });
                  await shipsQ.refetch();
                } catch (err) {
                  setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
                }
              }}
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              Create Shipment
            </button>
          </div>
          <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
            {(shipsQ.data ?? []).map((s) => (
              <div key={s.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span><strong className="font-mono">{s.shipment_number}</strong> · {s.origin} → {s.destination}</span>
                <span className="opacity-75">{s.status} ({s.tracking_status})</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "matching" && (
        <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
          <div className="mb-2 font-semibold">Three-Way Invoice Matches (PO vs GRN vs Bill)</div>
          {(matchQ.data ?? []).map((m) => (
            <div key={m.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
              <span>PO: {m.po_total} · Inv: {m.invoice_total}</span>
              <span className="font-medium">{m.match_status}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
