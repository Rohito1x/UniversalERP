"use client";

import { useQuery } from "@tanstack/react-query";
import { Download, Plus } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpOpenBlob, erpSend, type CustomerItem, type Paginated } from "@/services/erp-api";

export default function CustomersPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [search, setSearch] = useState("");
  const [fullName, setFullName] = useState("");
  const [ctype, setCtype] = useState<"individual" | "business">("individual");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [taxId, setTaxId] = useState("");
  const [creditLimit, setCreditLimit] = useState("0");
  const [openingBal, setOpeningBal] = useState("0");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const custQ = useQuery({
    queryKey: ["customers", activeTenantId, search],
    queryFn: () =>
      erpGet<Paginated<CustomerItem>>(
        accessToken!,
        `/api/v1/customers?page_size=50${search ? `&search=${encodeURIComponent(search)}` : ""}`,
      ),
    enabled: Boolean(accessToken && activeTenantId),
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to manage customers.</p>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold">Customers</h2>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
            Individual &amp; B2B accounts, credit limits, duplicate detection &amp; live receivables.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void erpOpenBlob(accessToken, "/api/v1/customers/export/csv", "customers.csv")}
          className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium"
          style={{ borderColor: "var(--tenant-border)" }}
        >
          <Download className="h-3.5 w-3.5" /> Export CSV
        </button>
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

      <section className="grid gap-3 rounded-xl border p-5 sm:grid-cols-2 lg:grid-cols-4" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
        <input placeholder="Customer / Company Name *" value={fullName} onChange={(e) => setFullName(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <select value={ctype} onChange={(e) => setCtype(e.target.value as "individual" | "business")} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
          <option value="individual">Individual</option>
          <option value="business">Business</option>
        </select>
        <input placeholder="Phone" value={phone} onChange={(e) => setPhone(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="PAN / VAT / Tax ID" value={taxId} onChange={(e) => setTaxId(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Credit Limit" value={creditLimit} onChange={(e) => setCreditLimit(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Opening Balance" value={openingBal} onChange={(e) => setOpeningBal(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <button
          type="button"
          disabled={!fullName}
          onClick={async () => {
            setNotice(null);
            try {
              const res = await erpSend<CustomerItem>(accessToken, "POST", "/api/v1/customers", {
                full_name: fullName,
                customer_type: ctype,
                phone: phone || undefined,
                email: email || undefined,
                tax_identifier: taxId || undefined,
                credit_limit: creditLimit,
                opening_balance: openingBal,
              });
              setFullName(""); setPhone(""); setEmail(""); setTaxId("");
              await custQ.refetch();
              const warn = res.duplicate_warnings?.length ? ` (${res.duplicate_warnings[0]})` : "";
              setNotice({ kind: "ok", text: `Customer ${res.customer_code} created.${warn}` });
            } catch (err) {
              setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
            }
          }}
          className="inline-flex items-center justify-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold disabled:opacity-50"
          style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
        >
          <Plus className="h-3.5 w-3.5" /> Add Customer
        </button>
      </section>

      <input type="search" placeholder="Search customers..." value={search} onChange={(e) => setSearch(e.target.value)} className="w-full max-w-sm rounded-lg border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }} />

      <div className="overflow-x-auto rounded-xl border" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
        <table className="w-full min-w-[680px] text-left text-xs">
          <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
            <tr><th className="p-3">Code</th><th className="p-3">Name</th><th className="p-3">Type</th><th className="p-3">Contact</th><th className="p-3">PAN/VAT</th><th className="p-3">Credit Limit</th><th className="p-3">Outstanding</th></tr>
          </thead>
          <tbody>
            {(custQ.data?.items ?? []).map((c) => (
              <tr key={c.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                <td className="p-3 font-mono font-semibold">{c.customer_code}</td>
                <td className="p-3">{c.full_name}</td>
                <td className="p-3 capitalize">{c.customer_type}</td>
                <td className="p-3">{c.phone ?? c.email ?? "—"}</td>
                <td className="p-3">{c.tax_identifier ?? "—"}</td>
                <td className="p-3">{c.credit_limit}</td>
                <td className="p-3 font-semibold">{c.outstanding_balance}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
