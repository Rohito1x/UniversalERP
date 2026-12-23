"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpSend } from "@/services/erp-api";

export default function BillingPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [hostname, setHostname] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const enabled = Boolean(accessToken && activeTenantId);
  const currentQ = useQuery({
    queryKey: ["sub-current", activeTenantId],
    queryFn: () => erpGet<{ subscription: Record<string, unknown> | null; entitlements: Array<{ feature_key: string; limit_value: number | null }> }>(accessToken!, "/api/v1/subscriptions/current"),
    enabled,
  });
  const plansQ = useQuery({
    queryKey: ["sub-plans"],
    queryFn: () => erpGet<Array<{ id: string; code: string; name: string; monthly_price: string; currency: string }>>(accessToken!, "/api/v1/subscriptions/plans"),
    enabled,
  });
  const invoicesQ = useQuery({
    queryKey: ["sub-invoices", activeTenantId],
    queryFn: () => erpGet<Array<{ id: string; invoice_number: string; total_amount: string; status: string }>>(accessToken!, "/api/v1/subscriptions/invoices"),
    enabled,
  });
  const domainsQ = useQuery({
    queryKey: ["sub-domains", activeTenantId],
    queryFn: () => erpGet<Array<{ id: string; hostname: string; dns_verified: boolean; tls_status: string }>>(accessToken!, "/api/v1/subscriptions/custom-domains"),
    enabled,
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to view Subscription &amp; Billing.</p>;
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
        <h1 className="text-2xl font-semibold">My Subscription &amp; Billing</h1>
        <p className="text-xs opacity-75">Manage your plan, entitlements, subscription invoices &amp; custom domain DNS verification.</p>
      </div>
      {notice && <div className="rounded border px-3 py-2 text-xs">{notice}</div>}

      <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
        <div className="mb-2 font-semibold">Current Subscription</div>
        <pre className="overflow-x-auto text-[11px] opacity-85">{JSON.stringify(currentQ.data ?? {}, null, 2)}</pre>
      </div>

      <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
        <div className="mb-2 font-semibold">Available Plans</div>
        {(plansQ.data ?? []).map((p) => (
          <div key={p.id} className="flex items-center justify-between border-b py-2 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
            <span><strong>{p.name}</strong> — {p.currency} {p.monthly_price}/mo</span>
            <button
              type="button"
              onClick={async () => {
                setNotice(null);
                try {
                  await erpSend(accessToken, "POST", "/api/v1/subscriptions/subscribe", { plan_id: p.id, billing_cycle: "monthly" });
                  setNotice("Subscription updated.");
                  await currentQ.refetch();
                  await invoicesQ.refetch();
                } catch (err) {
                  setNotice(err instanceof ApiRequestError ? err.message : "Failed.");
                }
              }}
              className="rounded border px-2 py-1 text-[11px]"
              style={inputStyle}
            >
              Select Plan
            </button>
          </div>
        ))}
      </div>

      <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
        <div className="mb-2 font-semibold">Subscription Invoices</div>
        {(invoicesQ.data ?? []).map((i) => (
          <div key={i.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
            <span className="font-mono">{i.invoice_number}</span>
            <span>{i.total_amount} ({i.status})</span>
          </div>
        ))}
      </div>

      <div className="space-y-2 rounded-lg border p-4 text-xs" style={cardStyle}>
        <div className="font-semibold">Custom White-Label Domain</div>
        <div className="flex flex-wrap gap-2">
          <input className={inputCls} style={inputStyle} placeholder="erp.yourcompany.com" value={hostname} onChange={(e) => setHostname(e.target.value)} />
          <button
            type="button"
            onClick={async () => {
              const res = await erpSend<{ dns_txt_verification_value: string }>(accessToken, "POST", "/api/v1/subscriptions/custom-domains", { hostname });
              setHostname("");
              setNotice(`Add DNS TXT record: ${res.dns_txt_verification_value}`);
              await domainsQ.refetch();
            }}
            className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
          >
            Register Domain
          </button>
        </div>
        {(domainsQ.data ?? []).map((d) => (
          <div key={d.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
            <span className="font-mono">{d.hostname}</span>
            <span>DNS: {d.dns_verified ? "Verified" : "Pending"} · TLS: {d.tls_status}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
