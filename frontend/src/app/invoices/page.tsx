"use client";

import { useQuery } from "@tanstack/react-query";
import { FileText, Plus, Send } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpOpenBlob, erpSend, type CustomerItem, type Paginated } from "@/services/erp-api";
import type { InvoiceRecord, InvoiceTemplateRecord } from "@/types/accounting";

export default function InvoicesPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [tab, setTab] = useState<"invoices" | "templates">("invoices");
  const [custId, setCustId] = useState("");
  const [desc, setDesc] = useState("");
  const [qty, setQty] = useState("1");
  const [price, setPrice] = useState("");
  const [invType, setInvType] = useState("tax_invoice");
  const [tplName, setTplName] = useState("");
  const [paperSize, setPaperSize] = useState("a4");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const enabled = Boolean(accessToken && activeTenantId);
  const invQ = useQuery({
    queryKey: ["invoices", activeTenantId],
    queryFn: () => erpGet<Paginated<InvoiceRecord>>(accessToken!, "/api/v1/invoices?page_size=50"),
    enabled,
  });
  const tplQ = useQuery({
    queryKey: ["invoice-templates", activeTenantId],
    queryFn: () => erpGet<InvoiceTemplateRecord[]>(accessToken!, "/api/v1/invoices/templates"),
    enabled,
  });
  const custQ = useQuery({
    queryKey: ["custs-inv", activeTenantId],
    queryFn: () => erpGet<Paginated<CustomerItem>>(accessToken!, "/api/v1/customers?page_size=100"),
    enabled,
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to manage invoices.</p>;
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
        <h2 className="text-2xl font-bold">Automated Invoicing</h2>
        <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
          Transaction-safe sequential numbering, immutable snapshots, GL posting, credit/debit notes &amp; A4/A5/Thermal PDFs.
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

      <div className="flex gap-2">
        {(["invoices", "templates"] as const).map((k) => (
          <button
            key={k}
            type="button"
            onClick={() => setTab(k)}
            className="rounded-lg border px-3 py-1.5 text-xs font-medium capitalize"
            style={{
              borderColor: tab === k ? "var(--brand-primary, var(--tenant-primary))" : "var(--tenant-border)",
              backgroundColor: tab === k ? "var(--brand-button-bg, var(--tenant-primary))" : "transparent",
              color: tab === k ? "var(--brand-button-text, var(--tenant-primary-foreground))" : "var(--tenant-text)",
            }}
          >
            {k === "invoices" ? "Invoices" : "Template Editor"}
          </button>
        ))}
      </div>

      {tab === "invoices" ? (
        <>
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-6" style={cardStyle}>
            <select value={invType} onChange={(e) => setInvType(e.target.value)} className={inputCls} style={inputStyle}>
              <option value="tax_invoice">Tax Invoice</option>
              <option value="sales_invoice">Sales Invoice</option>
              <option value="proforma_invoice">Proforma</option>
            </select>
            <select value={custId} onChange={(e) => setCustId(e.target.value)} className={inputCls} style={inputStyle}>
              <option value="">Customer *</option>
              {(custQ.data?.items ?? []).map((c) => (
                <option key={c.id} value={c.id}>{c.full_name}</option>
              ))}
            </select>
            <input placeholder="Line Description *" value={desc} onChange={(e) => setDesc(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Qty" value={qty} onChange={(e) => setQty(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Unit Price *" value={price} onChange={(e) => setPrice(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              disabled={!custId || !desc || !price}
              onClick={async () => {
                setNotice(null);
                try {
                  await erpSend(accessToken, "POST", "/api/v1/invoices", {
                    invoice_type: invType,
                    customer_id: custId,
                    issue_immediately: false,
                    items: [{ description: desc, quantity: qty, unit_price: price }],
                  });
                  setDesc("");
                  setPrice("");
                  await invQ.refetch();
                  setNotice({ kind: "ok", text: "Draft invoice created with sequential number." });
                } catch (err) {
                  setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
                }
              }}
              className="inline-flex items-center justify-center gap-1 rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              <Plus className="h-3.5 w-3.5" /> Create
            </button>
          </div>

          <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
            <table className="w-full min-w-[750px] text-left text-xs">
              <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
                <tr><th className="p-3">Number</th><th className="p-3">Type</th><th className="p-3">Date</th><th className="p-3">Tax</th><th className="p-3">Total</th><th className="p-3">Due</th><th className="p-3">Status</th><th className="p-3">Actions</th></tr>
              </thead>
              <tbody>
                {(invQ.data?.items ?? []).map((inv) => (
                  <tr key={inv.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-3 font-mono font-semibold">{inv.invoice_number}</td>
                    <td className="p-3 capitalize">{inv.invoice_type.replace("_", " ")}</td>
                    <td className="p-3">{inv.issue_date}</td>
                    <td className="p-3 font-mono">{inv.tax_total}</td>
                    <td className="p-3 font-mono font-semibold">{inv.currency} {inv.grand_total}</td>
                    <td className="p-3 font-mono">{inv.balance_due}</td>
                    <td className="p-3 capitalize">{inv.status}</td>
                    <td className="flex flex-wrap gap-1.5 p-3">
                      {inv.status === "draft" ? (
                        <button
                          type="button"
                          onClick={async () => {
                            await erpSend(accessToken, "POST", `/api/v1/invoices/${inv.id}/issue`);
                            await invQ.refetch();
                            setNotice({ kind: "ok", text: `Issued ${inv.invoice_number}.` });
                          }}
                          className="inline-flex items-center gap-1 rounded border px-2 py-1"
                          style={{ borderColor: "var(--tenant-border)" }}
                        >
                          <Send className="h-3 w-3" /> Issue
                        </button>
                      ) : null}
                      <button
                        type="button"
                        onClick={() => void erpOpenBlob(accessToken, `/api/v1/invoices/${inv.id}/pdf?paper_size=a4`)}
                        className="inline-flex items-center gap-1 rounded border px-2 py-1"
                        style={{ borderColor: "var(--tenant-border)" }}
                      >
                        <FileText className="h-3 w-3" /> A4
                      </button>
                      <button
                        type="button"
                        onClick={() => void erpOpenBlob(accessToken, `/api/v1/invoices/${inv.id}/pdf?paper_size=thermal_80`)}
                        className="rounded border px-2 py-1"
                        style={{ borderColor: "var(--tenant-border)" }}
                      >
                        80mm
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-3" style={cardStyle}>
            <input placeholder="Template Name *" value={tplName} onChange={(e) => setTplName(e.target.value)} className={inputCls} style={inputStyle} />
            <select value={paperSize} onChange={(e) => setPaperSize(e.target.value)} className={inputCls} style={inputStyle}>
              <option value="a4">A4 Standard</option>
              <option value="a5">A5 Half-Page</option>
              <option value="thermal_80">Thermal 80mm</option>
              <option value="thermal_58">Thermal 58mm</option>
            </select>
            <button
              type="button"
              disabled={!tplName}
              onClick={async () => {
                await erpSend(accessToken, "POST", "/api/v1/invoices/templates", {
                  name: tplName,
                  paper_size: paperSize,
                });
                setTplName("");
                await tplQ.refetch();
                setNotice({ kind: "ok", text: "Invoice template saved." });
              }}
              className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Save Template
            </button>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            {(tplQ.data ?? []).map((t) => (
              <div key={t.id} className="rounded-xl border p-4" style={cardStyle}>
                <p className="font-semibold">{t.name}</p>
                <p className="text-xs uppercase" style={{ color: "var(--tenant-text-muted)" }}>{t.paper_size}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
