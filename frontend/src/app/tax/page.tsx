"use client";

import { useQuery } from "@tanstack/react-query";
import { Percent, Save } from "lucide-react";
import { useEffect, useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpSend } from "@/services/erp-api";

interface TaxConfigResponse {
  pan_number: string | null;
  vat_number: string | null;
  is_vat_registered: boolean;
  currency: string;
  fiscal_year: string;
  invoice_prefix: string;
  default_tax_inclusive: boolean;
  disclaimer: string;
  categories: Array<{ id: string; code: string; name: string; tax_treatment: string }>;
  rates: Array<{ id: string; label: string; rate_percent: string; effective_from: string; effective_to: string | null }>;
}

interface TaxReportResponse {
  output_sales_tax: string;
  input_purchase_tax: string;
  input_expense_tax: string;
  tax_adjustments: string;
  net_vat_payable: string;
  breakdown: Array<{
    tax_type: string;
    category_code: string;
    taxable_amount: string;
    tax_amount: string;
    transaction_count: number;
  }>;
}

export default function TaxPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [pan, setPan] = useState("");
  const [vat, setVat] = useState("");
  const [vatReg, setVatReg] = useState(false);
  const [fy, setFy] = useState("");
  const [prefix, setPrefix] = useState("INV");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const enabled = Boolean(accessToken && activeTenantId);
  const cfgQ = useQuery({
    queryKey: ["tax-cfg", activeTenantId],
    queryFn: () => erpGet<TaxConfigResponse>(accessToken!, "/api/v1/tax/configuration"),
    enabled,
  });
  const repQ = useQuery({
    queryKey: ["tax-rep", activeTenantId],
    queryFn: () => erpGet<TaxReportResponse>(accessToken!, "/api/v1/tax/reports"),
    enabled,
  });

  useEffect(() => {
    if (cfgQ.data) {
      setPan(cfgQ.data.pan_number ?? "");
      setVat(cfgQ.data.vat_number ?? "");
      setVatReg(cfgQ.data.is_vat_registered);
      setFy(cfgQ.data.fiscal_year);
      setPrefix(cfgQ.data.invoice_prefix);
    }
  }, [cfgQ.data]);

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to configure tax settings.</p>;
  }

  const cardStyle = {
    backgroundColor: "var(--brand-card, var(--tenant-surface))",
    borderColor: "var(--tenant-border)",
  };
  const inputCls = "w-full rounded border px-3 py-2 text-xs";
  const inputStyle = { borderColor: "var(--tenant-border)", backgroundColor: "transparent" };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="flex items-center gap-2 text-2xl font-bold">
          <Percent className="h-6 w-6" /> Tax Configuration &amp; VAT Reports
        </h2>
        <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
          {cfgQ.data?.disclaimer ?? "Configurable effective-dated tax rules (Nepal-first, global-ready)."}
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

      <section className="grid gap-4 rounded-xl border p-5 sm:grid-cols-2 lg:grid-cols-5" style={cardStyle}>
        <label className="space-y-1 text-xs">
          <span>PAN Number</span>
          <input value={pan} onChange={(e) => setPan(e.target.value)} className={inputCls} style={inputStyle} />
        </label>
        <label className="space-y-1 text-xs">
          <span>VAT Number</span>
          <input value={vat} onChange={(e) => setVat(e.target.value)} className={inputCls} style={inputStyle} />
        </label>
        <label className="space-y-1 text-xs">
          <span>Fiscal Year</span>
          <input value={fy} onChange={(e) => setFy(e.target.value)} className={inputCls} style={inputStyle} />
        </label>
        <label className="space-y-1 text-xs">
          <span>Invoice Prefix</span>
          <input value={prefix} onChange={(e) => setPrefix(e.target.value)} className={inputCls} style={inputStyle} />
        </label>
        <div className="flex flex-col justify-end gap-2">
          <label className="inline-flex items-center gap-2 text-xs">
            <input type="checkbox" checked={vatReg} onChange={(e) => setVatReg(e.target.checked)} />
            VAT Registered
          </label>
          <button
            type="button"
            onClick={async () => {
              setNotice(null);
              try {
                await erpSend(accessToken, "PUT", "/api/v1/tax/configuration", {
                  pan_number: pan,
                  vat_number: vat,
                  is_vat_registered: vatReg,
                  fiscal_year: fy,
                  invoice_prefix: prefix,
                });
                await cfgQ.refetch();
                setNotice({ kind: "ok", text: "Tax configuration saved." });
              } catch (err) {
                setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
              }
            }}
            className="inline-flex items-center justify-center gap-1 rounded-lg px-3 py-2 text-xs font-semibold"
            style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
          >
            <Save className="h-3.5 w-3.5" /> Save Settings
          </button>
        </div>
      </section>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border p-4" style={cardStyle}>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>Output Sales Tax</p>
          <p className="mt-1 font-mono text-lg font-bold">{repQ.data?.output_sales_tax ?? "0.0000"}</p>
        </div>
        <div className="rounded-xl border p-4" style={cardStyle}>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>Recoverable Purchase Tax</p>
          <p className="mt-1 font-mono text-lg font-bold">{repQ.data?.input_purchase_tax ?? "0.0000"}</p>
        </div>
        <div className="rounded-xl border p-4" style={cardStyle}>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>Recoverable Expense Tax</p>
          <p className="mt-1 font-mono text-lg font-bold">{repQ.data?.input_expense_tax ?? "0.0000"}</p>
        </div>
        <div className="rounded-xl border p-4" style={cardStyle}>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>Net VAT Payable</p>
          <p className="mt-1 font-mono text-lg font-bold">{repQ.data?.net_vat_payable ?? "0.0000"}</p>
        </div>
      </div>

      <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
        <table className="w-full min-w-[550px] text-left text-xs">
          <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
            <tr><th className="p-3">Rate Label</th><th className="p-3">Rate %</th><th className="p-3">Effective From</th><th className="p-3">Effective To</th></tr>
          </thead>
          <tbody>
            {(cfgQ.data?.rates ?? []).map((r) => (
              <tr key={r.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                <td className="p-3 font-medium">{r.label}</td>
                <td className="p-3 font-mono">{r.rate_percent}%</td>
                <td className="p-3">{r.effective_from}</td>
                <td className="p-3">{r.effective_to ?? "Open-ended"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
