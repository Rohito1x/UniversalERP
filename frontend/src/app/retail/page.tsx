"use client";

import { useQuery } from "@tanstack/react-query";
import { ScanLine, ShoppingCart } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpSend } from "@/services/erp-api";

interface BarcodeResult {
  id: string;
  sku: string;
  barcode: string | null;
  name: string;
  selling_price: string;
  tax_rate: string;
}

export default function RetailPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<BarcodeResult[]>([]);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const enabled = Boolean(accessToken && activeTenantId);
  const dashQ = useQuery({
    queryKey: ["retail-dash", activeTenantId],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, "/api/v1/retail/dashboard"),
    enabled,
  });
  const sessionsQ = useQuery({
    queryKey: ["retail-sess", activeTenantId],
    queryFn: () => erpGet<Array<{ id: string; status: string; opening_cash: string; expected_cash: string }>>(accessToken!, "/api/v1/retail/sessions"),
    enabled,
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to open Retail POS.</p>;
  }

  const cardStyle = {
    backgroundColor: "var(--brand-card, var(--tenant-surface))",
    borderColor: "var(--tenant-border)",
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="flex items-center gap-2 text-2xl font-bold">
          <ShoppingCart className="h-6 w-6" /> Retail POS &amp; Wholesale
        </h2>
        <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
          Keyboard-friendly barcode lookup, cashier sessions, outlets, wholesale price lists &amp; dealers.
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

      <div className="grid gap-4 sm:grid-cols-3 lg:grid-cols-6">
        {Object.entries(dashQ.data ?? {}).map(([k, v]) => (
          <div key={k} className="rounded-xl border p-4" style={cardStyle}>
            <p className="text-[11px] capitalize" style={{ color: "var(--tenant-text-muted)" }}>{k.replace(/_/g, " ")}</p>
            <p className="mt-1 text-lg font-bold">{String(v ?? 0)}</p>
          </div>
        ))}
      </div>

      <section className="space-y-3 rounded-xl border p-4" style={cardStyle}>
        <p className="flex items-center gap-2 text-sm font-semibold">
          <ScanLine className="h-4 w-4" /> Barcode / SKU Lookup
        </p>
        <div className="flex gap-2">
          <input
            placeholder="Scan barcode or enter SKU/name..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && query.trim()) {
                void (async () => {
                  try {
                    const res = await erpGet<BarcodeResult[]>(
                      accessToken,
                      `/api/v1/retail/barcode-lookup?q=${encodeURIComponent(query.trim())}`,
                    );
                    setHits(res);
                  } catch (err) {
                    setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Lookup failed." });
                  }
                })();
              }
            }}
            className="flex-1 rounded border px-3 py-2 text-xs"
            style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }}
          />
          <button
            type="button"
            onClick={() =>
              void (async () => {
                if (!query.trim()) return;
                const res = await erpGet<BarcodeResult[]>(
                  accessToken,
                  `/api/v1/retail/barcode-lookup?q=${encodeURIComponent(query.trim())}`,
                );
                setHits(res);
              })()
            }
            className="rounded-lg px-4 py-2 text-xs font-semibold"
            style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
          >
            Search
          </button>
        </div>
        {hits.length > 0 ? (
          <div className="grid gap-2 sm:grid-cols-3">
            {hits.map((h) => (
              <div key={h.id} className="rounded border p-3 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                <p className="font-semibold">{h.name}</p>
                <p className="font-mono" style={{ color: "var(--tenant-text-muted)" }}>{h.sku} · {h.barcode ?? "No barcode"}</p>
                <p className="mt-1 font-bold">NPR {h.selling_price}</p>
              </div>
            ))}
          </div>
        ) : null}
      </section>

      <section className="overflow-x-auto rounded-xl border" style={cardStyle}>
        <div className="flex items-center justify-between border-b px-4 py-3 text-sm font-semibold" style={{ borderColor: "var(--tenant-border)" }}>
          <span>Cashier Sessions ({sessionsQ.data?.length ?? 0})</span>
          <button
            type="button"
            onClick={async () => {
              await erpSend(accessToken, "POST", "/api/v1/retail/terminals", {
                terminal_code: `POS-${Math.floor(Math.random() * 900 + 100)}`,
                name: "Counter Terminal",
              });
              await dashQ.refetch();
              setNotice({ kind: "ok", text: "POS terminal created." });
            }}
            className="rounded border px-2.5 py-1 text-xs"
            style={{ borderColor: "var(--tenant-border)" }}
          >
            + Add Terminal
          </button>
        </div>
        <table className="w-full text-left text-xs">
          <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
            <tr><th className="p-3">Session</th><th className="p-3">Opening Cash</th><th className="p-3">Expected Cash</th><th className="p-3">Status</th></tr>
          </thead>
          <tbody>
            {(sessionsQ.data ?? []).map((s) => (
              <tr key={s.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                <td className="p-3 font-mono">{s.id.slice(0, 8)}</td>
                <td className="p-3 font-mono">{s.opening_cash}</td>
                <td className="p-3 font-mono">{s.expected_cash}</td>
                <td className="p-3 capitalize">{s.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
