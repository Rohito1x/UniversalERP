"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import {
  erpGet,
  erpSend,
  type InventoryBalanceItem,
  type InventoryMovementItem,
  type Paginated,
  type ProductItem,
  type StockTransferItem,
  type WarehouseItem,
} from "@/services/erp-api";

export default function InventoryPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [tab, setTab] = useState<"stock" | "warehouses" | "movements" | "transfers">("stock");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const [whCode, setWhCode] = useState("");
  const [whName, setWhName] = useState("");
  const [adjWh, setAdjWh] = useState("");
  const [adjProd, setAdjProd] = useState("");
  const [adjDelta, setAdjDelta] = useState("");
  const [trSrc, setTrSrc] = useState("");
  const [trDst, setTrDst] = useState("");
  const [trProd, setTrProd] = useState("");
  const [trQty, setTrQty] = useState("");

  const enabled = Boolean(accessToken && activeTenantId);
  const stockQ = useQuery({
    queryKey: ["inv-stock", activeTenantId],
    queryFn: () => erpGet<InventoryBalanceItem[]>(accessToken!, "/api/v1/inventory"),
    enabled,
  });
  const whQ = useQuery({
    queryKey: ["warehouses", activeTenantId],
    queryFn: () => erpGet<WarehouseItem[]>(accessToken!, "/api/v1/warehouses"),
    enabled,
  });
  const movQ = useQuery({
    queryKey: ["inv-mov", activeTenantId],
    queryFn: () => erpGet<Paginated<InventoryMovementItem>>(accessToken!, "/api/v1/inventory/movements"),
    enabled,
  });
  const trQ = useQuery({
    queryKey: ["inv-tr", activeTenantId],
    queryFn: () => erpGet<StockTransferItem[]>(accessToken!, "/api/v1/inventory/transfers"),
    enabled,
  });
  const prodsQ = useQuery({
    queryKey: ["products-min", activeTenantId],
    queryFn: () => erpGet<Paginated<ProductItem>>(accessToken!, "/api/v1/products?page_size=100"),
    enabled,
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to view inventory.</p>;
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold">Inventory &amp; Warehouses</h2>
        <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
          Immutable append-only stock movement ledger protected by PostgreSQL row locks &amp; FORCE RLS.
        </p>
      </div>

      {notice ? (
        <div
          className="rounded-lg border px-4 py-2.5 text-sm"
          style={{
            borderColor: notice.kind === "ok" ? "var(--status-ok)" : "var(--status-error)",
            backgroundColor: notice.kind === "ok" ? "var(--status-ok-bg)" : "var(--status-error-bg)",
          }}
        >
          {notice.text}
        </div>
      ) : null}

      <div className="flex flex-wrap gap-2">
        {(["stock", "warehouses", "movements", "transfers"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className="rounded-lg border px-3.5 py-1.5 text-xs font-medium capitalize"
            style={{
              borderColor: tab === t ? "var(--brand-primary, var(--tenant-primary))" : "var(--tenant-border)",
              backgroundColor: tab === t ? "var(--brand-button-bg, var(--tenant-primary))" : "transparent",
              color: tab === t ? "var(--brand-button-text, var(--tenant-primary-foreground))" : "var(--tenant-text)",
            }}
          >
            {t}
          </button>
        ))}
      </div>

      {tab === "stock" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-4" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
            <select value={adjWh} onChange={(e) => setAdjWh(e.target.value)} className="rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
              <option value="">Warehouse...</option>
              {(whQ.data ?? []).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </select>
            <select value={adjProd} onChange={(e) => setAdjProd(e.target.value)} className="rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
              <option value="">Product...</option>
              {(prodsQ.data?.items ?? []).filter((p) => p.track_inventory).map((p) => <option key={p.id} value={p.id}>{p.sku} — {p.name}</option>)}
            </select>
            <input placeholder="Qty Delta (+/-)" value={adjDelta} onChange={(e) => setAdjDelta(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
            <button
              type="button"
              disabled={!adjWh || !adjProd || !adjDelta}
              onClick={async () => {
                setNotice(null);
                try {
                  await erpSend(accessToken, "POST", "/api/v1/inventory/adjustments", {
                    warehouse_id: adjWh,
                    product_id: adjProd,
                    quantity_delta: adjDelta,
                    notes: "Manual adjustment",
                  });
                  setAdjDelta("");
                  await stockQ.refetch();
                  await movQ.refetch();
                  setNotice({ kind: "ok", text: "Stock adjusted and ledger entry recorded." });
                } catch (err) {
                  setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
                }
              }}
              className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Post Adjustment
            </button>
          </div>
          <div className="overflow-x-auto rounded-xl border" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
            <table className="w-full min-w-[650px] text-left text-xs">
              <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
                <tr><th className="p-3">SKU</th><th className="p-3">Product</th><th className="p-3">Warehouse</th><th className="p-3">On Hand</th><th className="p-3">Avg Cost</th><th className="p-3">Value</th></tr>
              </thead>
              <tbody>
                {(stockQ.data ?? []).map((b) => (
                  <tr key={b.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-3 font-mono font-semibold">{b.variant_sku ?? b.product_sku}</td>
                    <td className="p-3">{b.product_name}</td>
                    <td className="p-3">{b.warehouse_name}</td>
                    <td className="p-3 font-semibold">{b.on_hand_qty}</td>
                    <td className="p-3">{b.avg_unit_cost}</td>
                    <td className="p-3">{b.stock_value}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {tab === "warehouses" ? (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 rounded-xl border p-4" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
            <input placeholder="Code (e.g. WH2)" value={whCode} onChange={(e) => setWhCode(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
            <input placeholder="Warehouse Name" value={whName} onChange={(e) => setWhName(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
            <button
              type="button"
              disabled={!whCode || !whName}
              onClick={async () => {
                setNotice(null);
                try {
                  await erpSend(accessToken, "POST", "/api/v1/warehouses", { code: whCode, name: whName });
                  setWhCode(""); setWhName("");
                  await whQ.refetch();
                  setNotice({ kind: "ok", text: "Warehouse created." });
                } catch (err) {
                  setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
                }
              }}
              className="rounded-lg px-4 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Add Warehouse
            </button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {(whQ.data ?? []).map((w) => (
              <div key={w.id} className="rounded-xl border p-4" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
                <p className="font-semibold">{w.name}</p>
                <p className="font-mono text-xs" style={{ color: "var(--tenant-text-muted)" }}>{w.code} {w.is_default ? "· Default" : ""}</p>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {tab === "movements" ? (
        <div className="overflow-x-auto rounded-xl border" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
              <tr><th className="p-3">Type</th><th className="p-3">Delta</th><th className="p-3">Unit Cost</th><th className="p-3">Balance After</th><th className="p-3">Notes</th><th className="p-3">When</th></tr>
            </thead>
            <tbody>
              {(movQ.data?.items ?? []).map((m) => (
                <tr key={m.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                  <td className="p-3 capitalize">{m.movement_type.replaceAll("_", " ")}</td>
                  <td className="p-3 font-mono font-semibold">{m.quantity_delta}</td>
                  <td className="p-3">{m.unit_cost}</td>
                  <td className="p-3">{m.balance_after}</td>
                  <td className="p-3">{m.notes ?? "—"}</td>
                  <td className="p-3">{new Date(m.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {tab === "transfers" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-5" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
            <select value={trSrc} onChange={(e) => setTrSrc(e.target.value)} className="rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
              <option value="">Source...</option>
              {(whQ.data ?? []).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </select>
            <select value={trDst} onChange={(e) => setTrDst(e.target.value)} className="rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
              <option value="">Destination...</option>
              {(whQ.data ?? []).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </select>
            <select value={trProd} onChange={(e) => setTrProd(e.target.value)} className="rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
              <option value="">Product...</option>
              {(prodsQ.data?.items ?? []).filter((p) => p.track_inventory).map((p) => <option key={p.id} value={p.id}>{p.sku}</option>)}
            </select>
            <input placeholder="Qty" value={trQty} onChange={(e) => setTrQty(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
            <button
              type="button"
              disabled={!trSrc || !trDst || !trProd || !trQty}
              onClick={async () => {
                setNotice(null);
                try {
                  await erpSend(accessToken, "POST", "/api/v1/inventory/transfers", {
                    source_warehouse_id: trSrc,
                    destination_warehouse_id: trDst,
                    items: [{ product_id: trProd, quantity: trQty }],
                  });
                  setTrQty("");
                  await trQ.refetch();
                  setNotice({ kind: "ok", text: "Draft transfer created. Dispatch & receive to move stock." });
                } catch (err) {
                  setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
                }
              }}
              className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Create Transfer
            </button>
          </div>
          <div className="space-y-2">
            {(trQ.data ?? []).map((tr) => (
              <div key={tr.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border p-4 text-xs" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
                <div>
                  <p className="font-mono font-semibold">{tr.transfer_number}</p>
                  <p className="capitalize" style={{ color: "var(--tenant-text-muted)" }}>Status: {tr.status}</p>
                </div>
                <div className="flex gap-2">
                  {(tr.status === "draft" || tr.status === "submitted" || tr.status === "approved") ? (
                    <button type="button" onClick={async () => { await erpSend(accessToken, "POST", `/api/v1/inventory/transfers/${tr.id}/dispatch`); await trQ.refetch(); await stockQ.refetch(); }} className="rounded border px-2.5 py-1">Dispatch</button>
                  ) : null}
                  {tr.status === "dispatched" ? (
                    <button type="button" onClick={async () => { await erpSend(accessToken, "POST", `/api/v1/inventory/transfers/${tr.id}/receive`); await trQ.refetch(); await stockQ.refetch(); }} className="rounded border px-2.5 py-1">Receive</button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
