"use client";

import { useQuery } from "@tanstack/react-query";
import { FileText } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import {
  erpGet,
  erpOpenBlob,
  erpSend,
  type Paginated,
  type ProductItem,
  type PurchaseDocItem,
  type SupplierItem,
} from "@/services/erp-api";

export default function PurchasesPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [suppId, setSuppId] = useState("");
  const [prodId, setProdId] = useState("");
  const [qty, setQty] = useState("1");
  const [unitPrice, setUnitPrice] = useState("");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const enabled = Boolean(accessToken && activeTenantId);
  const purchQ = useQuery({
    queryKey: ["purchases", activeTenantId],
    queryFn: () => erpGet<Paginated<PurchaseDocItem>>(accessToken!, "/api/v1/purchases?page_size=50"),
    enabled,
  });
  const suppsQ = useQuery({
    queryKey: ["suppliers-min", activeTenantId],
    queryFn: () => erpGet<Paginated<SupplierItem>>(accessToken!, "/api/v1/suppliers?page_size=100"),
    enabled,
  });
  const prodsQ = useQuery({
    queryKey: ["products-min", activeTenantId],
    queryFn: () => erpGet<Paginated<ProductItem>>(accessToken!, "/api/v1/products?page_size=100"),
    enabled,
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to manage purchases.</p>;
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold">Purchases &amp; Goods Receipt (GRN)</h2>
        <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
          Purchase orders never inflate stock — inventory increases strictly on confirmed goods receipt.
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

      <section className="grid gap-2 rounded-xl border p-4 sm:grid-cols-5" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
        <select value={suppId} onChange={(e) => setSuppId(e.target.value)} className="rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
          <option value="">Supplier...</option>
          {(suppsQ.data?.items ?? []).map((s) => <option key={s.id} value={s.id}>{s.business_name}</option>)}
        </select>
        <select value={prodId} onChange={(e) => setProdId(e.target.value)} className="rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
          <option value="">Product...</option>
          {(prodsQ.data?.items ?? []).map((p) => <option key={p.id} value={p.id}>{p.sku} — {p.name}</option>)}
        </select>
        <input placeholder="Qty" value={qty} onChange={(e) => setQty(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Unit Cost (optional)" value={unitPrice} onChange={(e) => setUnitPrice(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <button
          type="button"
          disabled={!suppId || !prodId}
          onClick={async () => {
            setNotice(null);
            try {
              await erpSend(accessToken, "POST", "/api/v1/purchases", {
                document_type: "purchase_order",
                supplier_id: suppId,
                items: [{ product_id: prodId, quantity: qty, unit_price: unitPrice || undefined }],
              });
              await purchQ.refetch();
              setNotice({ kind: "ok", text: "Draft PO created. Confirm then receive via GRN." });
            } catch (err) {
              setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
            }
          }}
          className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
          style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
        >
          New PO
        </button>
      </section>

      <div className="overflow-x-auto rounded-xl border" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
        <table className="w-full min-w-[700px] text-left text-xs">
          <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
            <tr><th className="p-3">Number</th><th className="p-3">Date</th><th className="p-3">Total</th><th className="p-3">Balance Due</th><th className="p-3">Status</th><th className="p-3">Actions</th></tr>
          </thead>
          <tbody>
            {(purchQ.data?.items ?? []).map((p) => (
              <tr key={p.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                <td className="p-3 font-mono font-semibold">{p.document_number}</td>
                <td className="p-3">{p.document_date}</td>
                <td className="p-3 font-semibold">{p.grand_total}</td>
                <td className="p-3">{p.balance_due}</td>
                <td className="p-3 capitalize">{p.status.replace("_", " ")}</td>
                <td className="flex flex-wrap gap-1.5 p-3">
                  {p.status === "draft" ? (
                    <button type="button" onClick={async () => {
                      await erpSend(accessToken, "POST", `/api/v1/purchases/${p.id}/confirm`);
                      await purchQ.refetch();
                    }} className="rounded border px-2 py-1">Confirm</button>
                  ) : null}
                  {(p.status === "confirmed" || p.status === "partially_received") && p.items.length > 0 ? (
                    <button type="button" onClick={async () => {
                      const remItems = p.items
                        .map((i) => ({
                          purchase_item_id: i.id,
                          quantity_received: String(Number(i.quantity) - Number(i.received_qty)),
                        }))
                        .filter((r) => Number(r.quantity_received) > 0);
                      await erpSend(accessToken, "POST", `/api/v1/purchases/${p.id}/receive`, { items: remItems });
                      await purchQ.refetch();
                      setNotice({ kind: "ok", text: `GRN received for ${p.document_number} — inventory updated.` });
                    }} className="rounded border px-2 py-1">Receive All</button>
                  ) : null}
                  <button type="button" onClick={() => void erpOpenBlob(accessToken, `/api/v1/purchases/${p.id}/pdf`)} className="inline-flex items-center gap-1 rounded border px-2 py-1">
                    <FileText className="h-3 w-3" /> PDF
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
