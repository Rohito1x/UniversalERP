"use client";

import { useQuery } from "@tanstack/react-query";
import { ChefHat, UtensilsCrossed } from "lucide-react";
import { useEffect, useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { erpGet, erpSend } from "@/services/erp-api";

export default function RestaurantPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [wsConnected, setWsConnected] = useState(false);

  const enabled = Boolean(accessToken && activeTenantId);
  const dashQ = useQuery({
    queryKey: ["rest-dash", activeTenantId],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, "/api/v1/restaurant/dashboard"),
    enabled,
  });
  const tablesQ = useQuery({
    queryKey: ["rest-tables", activeTenantId],
    queryFn: () => erpGet<Array<{ id: string; table_number: string; capacity: number; status: string }>>(accessToken!, "/api/v1/restaurant/tables"),
    enabled,
  });
  const ordersQ = useQuery({
    queryKey: ["rest-orders", activeTenantId],
    queryFn: () => erpGet<Array<{ id: string; order_number: string; order_type: string; status: string; grand_total: string }>>(accessToken!, "/api/v1/restaurant/orders?active_only=true"),
    enabled,
  });

  useEffect(() => {
    if (!accessToken || typeof window === "undefined") return;
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const url = `${proto}://${window.location.host}/api/v1/restaurant/ws/kds?token=${encodeURIComponent(accessToken)}`;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(url);
      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => setWsConnected(false);
      ws.onmessage = () => {
        void ordersQ.refetch();
        void dashQ.refetch();
      };
    } catch {
      setWsConnected(false);
    }
    return () => {
      ws?.close();
    };
  }, [accessToken]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to open Restaurant &amp; KDS.</p>;
  }

  const cardStyle = {
    backgroundColor: "var(--brand-card, var(--tenant-surface))",
    borderColor: "var(--tenant-border)",
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-2xl font-bold">
            <UtensilsCrossed className="h-6 w-6" /> Restaurant &amp; Kitchen Display (KDS)
          </h2>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
            Table management, digital menu, recipe ingredient deductions &amp; live WebSocket KDS.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs" style={cardStyle}>
          <ChefHat className="h-3.5 w-3.5" />
          KDS Stream: {wsConnected ? "Live" : "Polling"}
        </span>
      </div>

      <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
        {Object.entries(dashQ.data ?? {}).map(([k, v]) => (
          <div key={k} className="rounded-xl border p-4" style={cardStyle}>
            <p className="text-[11px] capitalize" style={{ color: "var(--tenant-text-muted)" }}>{k.replace(/_/g, " ")}</p>
            <p className="mt-1 text-lg font-bold">{String(v ?? 0)}</p>
          </div>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="rounded-xl border p-4" style={cardStyle}>
          <p className="mb-3 text-sm font-semibold">Tables ({tablesQ.data?.length ?? 0})</p>
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
            {(tablesQ.data ?? []).map((t) => (
              <div key={t.id} className="rounded-lg border p-3 text-center text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                <p className="font-bold">{t.table_number}</p>
                <p className="capitalize" style={{ color: "var(--tenant-text-muted)" }}>{t.status}</p>
                <p className="text-[11px]">Cap: {t.capacity}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-xl border p-4" style={cardStyle}>
          <p className="mb-3 text-sm font-semibold">Active Kitchen Queue ({ordersQ.data?.length ?? 0})</p>
          <div className="space-y-2">
            {(ordersQ.data ?? []).map((o) => (
              <div key={o.id} className="flex items-center justify-between rounded-lg border p-3 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                <div>
                  <p className="font-mono font-semibold">{o.order_number}</p>
                  <p className="capitalize" style={{ color: "var(--tenant-text-muted)" }}>{o.order_type.replace("_", " ")} · {o.status}</p>
                </div>
                <div className="flex gap-1.5">
                  {o.status === "new" ? (
                    <button type="button" onClick={async () => { await erpSend(accessToken, "POST", `/api/v1/restaurant/orders/${o.id}/status?status=preparing`); await ordersQ.refetch(); }} className="rounded border px-2 py-1">Prepare</button>
                  ) : null}
                  {o.status === "preparing" ? (
                    <button type="button" onClick={async () => { await erpSend(accessToken, "POST", `/api/v1/restaurant/orders/${o.id}/status?status=ready`); await ordersQ.refetch(); }} className="rounded border px-2 py-1">Ready</button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
