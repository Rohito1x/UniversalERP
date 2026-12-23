"use client";

import { useQuery } from "@tanstack/react-query";

import { useAuth } from "@/lib/auth-provider";
import { erpGet } from "@/services/erp-api";

export default function SupplierPortalPage() {
  const { accessToken, activeTenantId } = useAuth();
  const posQ = useQuery({
    queryKey: ["supp-portal-pos", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; document_number: string; document_date: string; grand_total: string; status: string }>>(
        accessToken!,
        "/api/v1/supplier-portal/purchase-orders",
      ),
    enabled: Boolean(accessToken && activeTenantId),
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Sign in with a linked supplier account to access the Supplier Portal.</p>;
  }

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Supplier Portal</h1>
        <p className="text-xs opacity-75">View strictly your own assigned purchase orders.</p>
      </div>
      <div
        className="rounded-lg border p-4 text-xs"
        style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
      >
        {(posQ.data ?? []).map((po) => (
          <div key={po.id} className="flex justify-between border-b py-2 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
            <span><strong className="font-mono">{po.document_number}</strong> · {po.document_date}</span>
            <span>{po.grand_total} ({po.status})</span>
          </div>
        ))}
        {(posQ.data ?? []).length === 0 && <p className="opacity-60">No purchase orders assigned.</p>}
      </div>
    </div>
  );
}
