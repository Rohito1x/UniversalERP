"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpSend, type Paginated, type SupplierItem } from "@/services/erp-api";

export default function SuppliersPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [search, setSearch] = useState("");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [taxId, setTaxId] = useState("");
  const [openingBal, setOpeningBal] = useState("0");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const suppQ = useQuery({
    queryKey: ["suppliers", activeTenantId, search],
    queryFn: () =>
      erpGet<Paginated<SupplierItem>>(
        accessToken!,
        `/api/v1/suppliers?page_size=50${search ? `&search=${encodeURIComponent(search)}` : ""}`,
      ),
    enabled: Boolean(accessToken && activeTenantId),
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to manage suppliers.</p>;
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold">Suppliers</h2>
        <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
          Vendor directory, PAN/VAT identifiers &amp; live outstanding payable balances.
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

      <section className="grid gap-3 rounded-xl border p-5 sm:grid-cols-2 lg:grid-cols-5" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
        <input placeholder="Business Name *" value={name} onChange={(e) => setName(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Phone" value={phone} onChange={(e) => setPhone(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="PAN / VAT" value={taxId} onChange={(e) => setTaxId(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <div className="flex gap-2">
          <input placeholder="Opening Pay." value={openingBal} onChange={(e) => setOpeningBal(e.target.value)} className="w-1/2 rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
          <button
            type="button"
            disabled={!name}
            onClick={async () => {
              setNotice(null);
              try {
                const res = await erpSend<SupplierItem>(accessToken, "POST", "/api/v1/suppliers", {
                  business_name: name,
                  phone: phone || undefined,
                  email: email || undefined,
                  tax_identifier: taxId || undefined,
                  opening_balance: openingBal,
                });
                setName(""); setPhone(""); setEmail(""); setTaxId("");
                await suppQ.refetch();
                setNotice({ kind: "ok", text: `Supplier ${res.supplier_code} created.` });
              } catch (err) {
                setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
              }
            }}
            className="inline-flex w-1/2 items-center justify-center gap-1 rounded-lg px-2 py-2 text-xs font-semibold disabled:opacity-50"
            style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
          >
            <Plus className="h-3.5 w-3.5" /> Add
          </button>
        </div>
      </section>

      <input type="search" placeholder="Search suppliers..." value={search} onChange={(e) => setSearch(e.target.value)} className="w-full max-w-sm rounded-lg border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }} />

      <div className="overflow-x-auto rounded-xl border" style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}>
        <table className="w-full min-w-[650px] text-left text-xs">
          <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
            <tr><th className="p-3">Code</th><th className="p-3">Business</th><th className="p-3">Contact</th><th className="p-3">PAN/VAT</th><th className="p-3">Payable</th></tr>
          </thead>
          <tbody>
            {(suppQ.data?.items ?? []).map((s) => (
              <tr key={s.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                <td className="p-3 font-mono font-semibold">{s.supplier_code}</td>
                <td className="p-3">{s.business_name}</td>
                <td className="p-3">{s.phone ?? s.email ?? "—"}</td>
                <td className="p-3">{s.tax_identifier ?? "—"}</td>
                <td className="p-3 font-semibold">{s.outstanding_payable}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
