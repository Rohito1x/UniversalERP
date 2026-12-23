"use client";

import { useQuery } from "@tanstack/react-query";
import { FileText, Plus } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpOpenBlob, erpSend, type ExpenseRecord, type Paginated } from "@/services/erp-api";

export default function ExpensesPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [desc, setDesc] = useState("");
  const [amount, setAmount] = useState("");
  const [tax, setTax] = useState("0");
  const [vendor, setVendor] = useState("");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const expQ = useQuery({
    queryKey: ["expenses", activeTenantId],
    queryFn: () => erpGet<Paginated<ExpenseRecord>>(accessToken!, "/api/v1/expenses?page_size=50"),
    enabled: Boolean(accessToken && activeTenantId),
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to record expenses.</p>;
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold">Operational Expenses</h2>
        <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
          Basic expense recording, approval states &amp; branded receipt PDFs (GL posting in Phase 6).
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
        <input placeholder="Description *" value={desc} onChange={(e) => setDesc(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Vendor / Payee" value={vendor} onChange={(e) => setVendor(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Amount *" value={amount} onChange={(e) => setAmount(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Tax Amount" value={tax} onChange={(e) => setTax(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <button
          type="button"
          disabled={!desc || !amount}
          onClick={async () => {
            setNotice(null);
            try {
              await erpSend(accessToken, "POST", "/api/v1/expenses", {
                description: desc,
                vendor_name: vendor || undefined,
                amount,
                tax_amount: tax,
              });
              setDesc(""); setVendor(""); setAmount(""); setTax("0");
              await expQ.refetch();
              setNotice({ kind: "ok", text: "Expense recorded." });
            } catch (err) {
              setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
            }
          }}
          className="inline-flex items-center justify-center gap-1 rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
          style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
        >
          <Plus className="h-3.5 w-3.5" /> Record
        </button>
      </section>

      <div className="overflow-x-auto rounded-xl border" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
        <table className="w-full min-w-[650px] text-left text-xs">
          <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
            <tr><th className="p-3">Number</th><th className="p-3">Description</th><th className="p-3">Vendor</th><th className="p-3">Total</th><th className="p-3">Status</th><th className="p-3">Actions</th></tr>
          </thead>
          <tbody>
            {(expQ.data?.items ?? []).map((ex) => (
              <tr key={ex.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                <td className="p-3 font-mono font-semibold">{ex.expense_number}</td>
                <td className="p-3">{ex.description}</td>
                <td className="p-3">{ex.vendor_name ?? "—"}</td>
                <td className="p-3 font-semibold">{ex.total_amount}</td>
                <td className="p-3 capitalize">{ex.status}</td>
                <td className="flex gap-1.5 p-3">
                  {ex.status === "draft" ? (
                    <button type="button" onClick={async () => {
                      await erpSend(accessToken, "POST", `/api/v1/expenses/${ex.id}/approve`);
                      await expQ.refetch();
                    }} className="rounded border px-2 py-1">Approve</button>
                  ) : null}
                  <button type="button" onClick={() => void erpOpenBlob(accessToken, `/api/v1/expenses/${ex.id}/pdf`)} className="inline-flex items-center gap-1 rounded border px-2 py-1">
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
