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
  type CustomerItem,
  type OrderRecord,
  type Paginated,
  type ProductItem,
  type QuotationItem,
  type SalesDocItem,
} from "@/services/erp-api";

export default function SalesPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [tab, setTab] = useState<"sales" | "quotations" | "orders">("sales");
  const [custId, setCustId] = useState("");
  const [prodId, setProdId] = useState("");
  const [qty, setQty] = useState("1");
  const [paidAmt, setPaidAmt] = useState("0");
  const [isCredit, setIsCredit] = useState(false);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const enabled = Boolean(accessToken && activeTenantId);
  const salesQ = useQuery({
    queryKey: ["sales", activeTenantId],
    queryFn: () => erpGet<Paginated<SalesDocItem>>(accessToken!, "/api/v1/sales?page_size=50"),
    enabled,
  });
  const quotesQ = useQuery({
    queryKey: ["quotations", activeTenantId],
    queryFn: () => erpGet<QuotationItem[]>(accessToken!, "/api/v1/quotations"),
    enabled,
  });
  const ordersQ = useQuery({
    queryKey: ["orders", activeTenantId],
    queryFn: () => erpGet<OrderRecord[]>(accessToken!, "/api/v1/orders"),
    enabled,
  });
  const custsQ = useQuery({
    queryKey: ["customers-min", activeTenantId],
    queryFn: () => erpGet<Paginated<CustomerItem>>(accessToken!, "/api/v1/customers?page_size=100"),
    enabled,
  });
  const prodsQ = useQuery({
    queryKey: ["products-min", activeTenantId],
    queryFn: () => erpGet<Paginated<ProductItem>>(accessToken!, "/api/v1/products?page_size=100"),
    enabled,
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to manage sales.</p>;
  }

  const createSaleOrQuote = async (kind: "sale" | "quote") => {
    setNotice(null);
    try {
      if (kind === "quote") {
        await erpSend(accessToken, "POST", "/api/v1/quotations", {
          customer_id: custId,
          items: [{ product_id: prodId, quantity: qty }],
        });
        await quotesQ.refetch();
        setNotice({ kind: "ok", text: "Quotation created with immutable snapshot." });
      } else {
        await erpSend(accessToken, "POST", "/api/v1/sales", {
          document_type: "sales_invoice",
          customer_id: custId,
          is_credit_sale: isCredit,
          paid_amount: isCredit ? "0" : paidAmt,
          items: [{ product_id: prodId, quantity: qty }],
        });
        await salesQ.refetch();
        setNotice({ kind: "ok", text: "Draft sales document created. Confirm to dispatch stock." });
      }
    } catch (err) {
      setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold">Sales, Quotations &amp; Orders</h2>
        <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
          Server-side decimal calculations, immutable snapshots, atomic stock dispatch &amp; branded A4 PDFs.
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
        {(["sales", "quotations", "orders"] as const).map((t) => (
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

      {/* Quick creator */}
      <section className="grid gap-2 rounded-xl border p-4 sm:grid-cols-6" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
        <select value={custId} onChange={(e) => setCustId(e.target.value)} className="rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
          <option value="">Customer...</option>
          {(custsQ.data?.items ?? []).map((c) => <option key={c.id} value={c.id}>{c.full_name}</option>)}
        </select>
        <select value={prodId} onChange={(e) => setProdId(e.target.value)} className="rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
          <option value="">Product...</option>
          {(prodsQ.data?.items ?? []).map((p) => <option key={p.id} value={p.id}>{p.sku} — {p.name}</option>)}
        </select>
        <input placeholder="Qty" value={qty} onChange={(e) => setQty(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Paid Amount" disabled={isCredit} value={paidAmt} onChange={(e) => setPaidAmt(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <label className="inline-flex items-center gap-1.5 text-xs">
          <input type="checkbox" checked={isCredit} onChange={(e) => setIsCredit(e.target.checked)} /> Credit sale
        </label>
        <div className="flex gap-1.5">
          <button type="button" disabled={!custId || !prodId} onClick={() => void createSaleOrQuote("sale")} className="w-1/2 rounded px-2 py-2 text-xs font-semibold disabled:opacity-50" style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}>New Sale</button>
          <button type="button" disabled={!custId || !prodId} onClick={() => void createSaleOrQuote("quote")} className="w-1/2 rounded border px-2 py-2 text-xs font-medium disabled:opacity-50" style={{ borderColor: "var(--tenant-border)" }}>Quote</button>
        </div>
      </section>

      {tab === "sales" ? (
        <div className="overflow-x-auto rounded-xl border" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
          <table className="w-full min-w-[700px] text-left text-xs">
            <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
              <tr><th className="p-3">Number</th><th className="p-3">Date</th><th className="p-3">Total</th><th className="p-3">Paid / Due</th><th className="p-3">Status</th><th className="p-3">Actions</th></tr>
            </thead>
            <tbody>
              {(salesQ.data?.items ?? []).map((s) => (
                <tr key={s.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                  <td className="p-3 font-mono font-semibold">{s.document_number}</td>
                  <td className="p-3">{s.document_date}</td>
                  <td className="p-3 font-semibold">{s.grand_total}</td>
                  <td className="p-3">{s.paid_amount} / {s.balance_due}</td>
                  <td className="p-3 capitalize">{s.status.replace("_", " ")}</td>
                  <td className="flex flex-wrap gap-1.5 p-3">
                    {s.status === "draft" ? (
                      <button type="button" onClick={async () => {
                        try {
                          await erpSend(accessToken, "POST", `/api/v1/sales/${s.id}/confirm`);
                          await salesQ.refetch();
                          setNotice({ kind: "ok", text: `${s.document_number} confirmed & stock dispatched.` });
                        } catch (err) {
                          setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
                        }
                      }} className="rounded border px-2 py-1">Confirm</button>
                    ) : null}
                    {s.status !== "draft" ? (
                      <button type="button" onClick={() => void erpOpenBlob(accessToken, `/api/v1/sales/${s.id}/pdf`)} className="inline-flex items-center gap-1 rounded border px-2 py-1">
                        <FileText className="h-3 w-3" /> PDF
                      </button>
                    ) : null}
                    {s.status !== "cancelled" ? (
                      <button type="button" onClick={async () => {
                        await erpSend(accessToken, "POST", `/api/v1/sales/${s.id}/cancel`);
                        await salesQ.refetch();
                      }} className="rounded border px-2 py-1" style={{ color: "var(--status-error)" }}>Cancel</button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {tab === "quotations" ? (
        <div className="space-y-2">
          {(quotesQ.data ?? []).map((q) => (
            <div key={q.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border p-4 text-xs" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
              <div>
                <p className="font-mono font-semibold">{q.quotation_number} · {q.grand_total}</p>
                <p className="capitalize" style={{ color: "var(--tenant-text-muted)" }}>{q.quotation_date} · {q.status}</p>
              </div>
              <div className="flex gap-2">
                <button type="button" onClick={() => void erpOpenBlob(accessToken, `/api/v1/quotations/${q.id}/pdf`)} className="rounded border px-2.5 py-1">PDF</button>
                {q.status !== "converted" ? (
                  <button type="button" onClick={async () => {
                    await erpSend(accessToken, "POST", `/api/v1/quotations/${q.id}/convert`);
                    await quotesQ.refetch();
                    await ordersQ.refetch();
                    setNotice({ kind: "ok", text: "Converted quotation to confirmed order." });
                  }} className="rounded px-2.5 py-1 font-medium" style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}>Convert to Order</button>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      ) : null}

      {tab === "orders" ? (
        <div className="space-y-2">
          {(ordersQ.data ?? []).map((o) => (
            <div key={o.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border p-4 text-xs" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
              <div>
                <p className="font-mono font-semibold">{o.order_number} · {o.grand_total}</p>
                <p className="capitalize" style={{ color: "var(--tenant-text-muted)" }}>{o.order_date} · {o.status}</p>
              </div>
              <select
                value={o.status}
                onChange={async (e) => {
                  await erpSend(accessToken, "PUT", `/api/v1/orders/${o.id}/status`, { status: e.target.value });
                  await ordersQ.refetch();
                }}
                className="rounded border px-2 py-1 text-xs"
                style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}
              >
                {["draft", "confirmed", "processing", "fulfilled", "cancelled"].map((st) => (
                  <option key={st} value={st}>{st}</option>
                ))}
              </select>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
