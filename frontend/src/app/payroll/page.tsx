"use client";

import { useQuery } from "@tanstack/react-query";
import { FileText, Play, Wallet } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpOpenBlob, erpSend } from "@/services/erp-api";

export default function PayrollPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [tab, setTab] = useState<"runs" | "tax" | "payslips">("runs");
  const [pCode, setPCode] = useState("2083-M08");
  const [pName, setPName] = useState("Mangsir 2083");
  const [fy, setFy] = useState("2083/84");
  const [pfEmp, setPfEmp] = useState("10");
  const [pfEr, setPfEr] = useState("10");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const enabled = Boolean(accessToken && activeTenantId);
  const periodsQ = useQuery({
    queryKey: ["pay-periods", activeTenantId],
    queryFn: () => erpGet<Array<{ id: string; code: string; name: string; status: string }>>(accessToken!, "/api/v1/payroll/periods"),
    enabled,
  });
  const runsQ = useQuery({
    queryKey: ["pay-runs", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; run_number: string; total_gross: string; total_net: string; employee_count: number; status: string }>>(
        accessToken!,
        "/api/v1/payroll/runs",
      ),
    enabled,
  });
  const rulesQ = useQuery({
    queryKey: ["pay-rules", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; fiscal_year: string; filing_status: string; version: number; pf_employee_percent: string; ssf_employee_percent: string }>>(
        accessToken!,
        "/api/v1/payroll/tax-rules",
      ),
    enabled: enabled && tab === "tax",
  });
  const slipsQ = useQuery({
    queryKey: ["pay-slips", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; payslip_number: string; period_name: string; employee_name: string; net_salary: string }>>(
        accessToken!,
        "/api/v1/payroll/payslips",
      ),
    enabled: enabled && tab === "payslips",
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to manage Payroll.</p>;
  }

  const cardStyle = {
    backgroundColor: "var(--brand-card, var(--tenant-surface))",
    borderColor: "var(--tenant-border)",
  };
  const inputCls = "rounded border px-3 py-2 text-xs";
  const inputStyle = { borderColor: "var(--tenant-border)", backgroundColor: "transparent" };

  const runAction = async (fn: () => Promise<void>, ok: string) => {
    setNotice(null);
    try {
      await fn();
      setNotice({ kind: "ok", text: ok });
    } catch (err) {
      setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="flex items-center gap-2 text-2xl font-bold">
          <Wallet className="h-6 w-6" /> Payroll &amp; Nepal Tax Rules
        </h2>
        <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
          Strict Decimal payroll runs, effective-dated progressive tax slabs, PF/SSF, Phase 6 GL journals &amp; immutable payslips.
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
        {(["runs", "tax", "payslips"] as const).map((k) => (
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
            {k === "runs" ? "Payroll Runs" : k === "tax" ? "Tax Rules (Nepal)" : "Payslips"}
          </button>
        ))}
      </div>

      {tab === "runs" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-3" style={cardStyle}>
            <input placeholder="Period Code" value={pCode} onChange={(e) => setPCode(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Period Name" value={pName} onChange={(e) => setPName(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              onClick={() =>
                void runAction(async () => {
                  const today = new Date().toISOString().slice(0, 10);
                  await erpSend(accessToken, "POST", "/api/v1/payroll/periods", {
                    code: pCode,
                    name: pName,
                    start_date: today,
                    end_date: today,
                  });
                  await periodsQ.refetch();
                }, "Payroll period created.")
              }
              className="rounded-lg px-3 py-2 text-xs font-semibold"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Create Period
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            {(periodsQ.data ?? []).map((p) => (
              <div key={p.id} className="flex items-center justify-between rounded-xl border p-4" style={cardStyle}>
                <div>
                  <p className="font-mono text-xs font-semibold">{p.code}</p>
                  <p className="text-xs">{p.name} ({p.status})</p>
                </div>
                {p.status === "open" ? (
                  <button
                    type="button"
                    onClick={() =>
                      void runAction(async () => {
                        await erpSend(accessToken, "POST", `/api/v1/payroll/periods/${p.id}/run`);
                        await runsQ.refetch();
                      }, `Draft payroll run generated for ${p.code}.`)
                    }
                    className="inline-flex items-center gap-1 rounded border px-2 py-1 text-xs"
                    style={{ borderColor: "var(--tenant-border)" }}
                  >
                    <Play className="h-3 w-3" /> Run
                  </button>
                ) : null}
              </div>
            ))}
          </div>

          <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
            <table className="w-full min-w-[650px] text-left text-xs">
              <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
                <tr><th className="p-3">Run</th><th className="p-3">Employees</th><th className="p-3">Gross</th><th className="p-3">Net</th><th className="p-3">Status</th><th className="p-3">Actions</th></tr>
              </thead>
              <tbody>
                {(runsQ.data ?? []).map((r) => (
                  <tr key={r.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-3 font-mono font-semibold">{r.run_number}</td>
                    <td className="p-3">{r.employee_count}</td>
                    <td className="p-3 font-mono">{r.total_gross}</td>
                    <td className="p-3 font-mono font-semibold">{r.total_net}</td>
                    <td className="p-3 capitalize">{r.status}</td>
                    <td className="flex gap-1.5 p-3">
                      {r.status === "draft" ? (
                        <button type="button" onClick={() => void runAction(async () => { await erpSend(accessToken, "POST", `/api/v1/payroll/runs/${r.id}/finalize`); await Promise.all([runsQ.refetch(), periodsQ.refetch()]); }, `Finalized ${r.run_number} & posted GL journal.`)} className="rounded border px-2 py-1">Finalize &amp; Post</button>
                      ) : null}
                      {r.status === "finalized" ? (
                        <button type="button" onClick={() => void runAction(async () => { await erpSend(accessToken, "POST", `/api/v1/payroll/runs/${r.id}/reverse`); await Promise.all([runsQ.refetch(), periodsQ.refetch()]); }, `Reversed ${r.run_number}.`)} className="rounded border px-2 py-1">Reverse</button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {tab === "tax" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-4" style={cardStyle}>
            <input placeholder="Fiscal Year (e.g. 2083/84)" value={fy} onChange={(e) => setFy(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="PF Employee %" value={pfEmp} onChange={(e) => setPfEmp(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="PF Employer %" value={pfEr} onChange={(e) => setPfEr(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              onClick={() =>
                void runAction(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/payroll/tax-rules", {
                    country_iso: "NP",
                    fiscal_year: fy,
                    filing_status: "single",
                    effective_from: "2026-07-17",
                    pf_employee_percent: pfEmp,
                    pf_employer_percent: pfEr,
                    slabs: [
                      { up_to: "500000", rate_percent: "1" },
                      { up_to: "700000", rate_percent: "10" },
                      { up_to: null, rate_percent: "20" },
                    ],
                  });
                  await rulesQ.refetch();
                }, "Versioned payroll tax rule saved.")
              }
              className="rounded-lg px-3 py-2 text-xs font-semibold"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Add Tax Rule Version
            </button>
          </div>
          <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
            <table className="w-full text-left text-xs">
              <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
                <tr><th className="p-3">FY</th><th className="p-3">Status</th><th className="p-3">Version</th><th className="p-3">PF Emp %</th><th className="p-3">SSF Emp %</th></tr>
              </thead>
              <tbody>
                {(rulesQ.data ?? []).map((r) => (
                  <tr key={r.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-3 font-mono">{r.fiscal_year}</td>
                    <td className="p-3 capitalize">{r.filing_status}</td>
                    <td className="p-3">v{r.version}</td>
                    <td className="p-3 font-mono">{r.pf_employee_percent}%</td>
                    <td className="p-3 font-mono">{r.ssf_employee_percent}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {tab === "payslips" ? (
        <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
          <table className="w-full text-left text-xs">
            <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
              <tr><th className="p-3">Payslip</th><th className="p-3">Period</th><th className="p-3">Employee</th><th className="p-3">Net Salary</th><th className="p-3">PDF</th></tr>
            </thead>
            <tbody>
              {(slipsQ.data ?? []).map((s) => (
                <tr key={s.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                  <td className="p-3 font-mono font-semibold">{s.payslip_number}</td>
                  <td className="p-3">{s.period_name}</td>
                  <td className="p-3">{s.employee_name}</td>
                  <td className="p-3 font-mono font-semibold">{s.net_salary}</td>
                  <td className="p-3">
                    <button type="button" onClick={() => void erpOpenBlob(accessToken, `/api/v1/payroll/payslips/${s.id}/pdf`)} className="inline-flex items-center gap-1 rounded border px-2 py-1">
                      <FileText className="h-3 w-3" /> PDF
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
