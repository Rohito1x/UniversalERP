"use client";

import { useQuery } from "@tanstack/react-query";
import { BookOpen, Building, Landmark, Plus, RotateCcw, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpSend, type CustomerItem, type Paginated, type SupplierItem } from "@/services/erp-api";
import type {
  AccountRecord,
  AgingReport,
  BankAccountRecord,
  BankReconciliationRecord,
  CashAccountRecord,
  FiscalYearRecord,
  FixedAssetRecord,
  JournalRecord,
} from "@/types/accounting";

type TabKey =
  | "overview"
  | "coa"
  | "journals"
  | "ar"
  | "ap"
  | "banking"
  | "fiscal"
  | "assets";

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: "overview", label: "Overview" },
  { key: "coa", label: "Chart of Accounts" },
  { key: "journals", label: "Journals" },
  { key: "ar", label: "Receivables (AR)" },
  { key: "ap", label: "Payables (AP)" },
  { key: "banking", label: "Bank & Cash" },
  { key: "fiscal", label: "Fiscal Years" },
  { key: "assets", label: "Fixed Assets" },
];

export default function AccountingPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [tab, setTab] = useState<TabKey>("overview");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // CoA form
  const [accCode, setAccCode] = useState("");
  const [accName, setAccName] = useState("");
  const [accType, setAccType] = useState("expense");
  const [template, setTemplate] = useState("standard");

  // Manual journal form
  const [jDesc, setJDesc] = useState("");
  const [jDrAcc, setJDrAcc] = useState("");
  const [jCrAcc, setJCrAcc] = useState("");
  const [jAmt, setJAmt] = useState("");

  // Payment forms
  const [cpCustId, setCpCustId] = useState("");
  const [cpAmt, setCpAmt] = useState("");
  const [spSuppId, setSpSuppId] = useState("");
  const [spAmt, setSpAmt] = useState("");

  // Bank form
  const [bankCode, setBankCode] = useState("");
  const [bankName, setBankName] = useState("");
  const [bankAccName, setBankAccName] = useState("");
  const [recBankId, setRecBankId] = useState("");
  const [recBalance, setRecBalance] = useState("0");
  const [recCsv, setRecCsv] = useState("");

  // Fiscal year form
  const [fyName, setFyName] = useState("2083/84");
  const [fyStart, setFyStart] = useState("2026-07-17");
  const [fyEnd, setFyEnd] = useState("2027-07-16");
  const [fyCal, setFyCal] = useState("nepal_bs");

  // Fixed asset form
  const [faCode, setFaCode] = useState("");
  const [faName, setFaName] = useState("");
  const [faCost, setFaCost] = useState("");
  const [faLife, setFaLife] = useState("60");

  const enabled = Boolean(accessToken && activeTenantId);

  const accountsQ = useQuery({
    queryKey: ["coa", activeTenantId],
    queryFn: () => erpGet<AccountRecord[]>(accessToken!, "/api/v1/accounting/accounts"),
    enabled,
  });
  const journalsQ = useQuery({
    queryKey: ["journals", activeTenantId],
    queryFn: () => erpGet<Paginated<JournalRecord>>(accessToken!, "/api/v1/accounting/journals?page_size=50"),
    enabled,
  });
  const tbQ = useQuery({
    queryKey: ["tb-mini", activeTenantId],
    queryFn: () =>
      erpGet<{ total_debit: string; total_credit: string; is_balanced: boolean }>(
        accessToken!,
        "/api/v1/accounting/trial-balance",
      ),
    enabled,
  });
  const arAgingQ = useQuery({
    queryKey: ["ar-aging", activeTenantId],
    queryFn: () => erpGet<AgingReport>(accessToken!, "/api/v1/accounting/receivables/aging"),
    enabled,
  });
  const apAgingQ = useQuery({
    queryKey: ["ap-aging", activeTenantId],
    queryFn: () => erpGet<AgingReport>(accessToken!, "/api/v1/accounting/payables/aging"),
    enabled,
  });
  const banksQ = useQuery({
    queryKey: ["banks", activeTenantId],
    queryFn: () => erpGet<BankAccountRecord[]>(accessToken!, "/api/v1/accounting/bank-accounts"),
    enabled,
  });
  const cashQ = useQuery({
    queryKey: ["cash", activeTenantId],
    queryFn: () => erpGet<CashAccountRecord[]>(accessToken!, "/api/v1/accounting/cash-accounts"),
    enabled,
  });
  const recsQ = useQuery({
    queryKey: ["bank-recs", activeTenantId],
    queryFn: () => erpGet<BankReconciliationRecord[]>(accessToken!, "/api/v1/accounting/bank-reconciliation"),
    enabled,
  });
  const fysQ = useQuery({
    queryKey: ["fiscal-years", activeTenantId],
    queryFn: () => erpGet<FiscalYearRecord[]>(accessToken!, "/api/v1/accounting/fiscal-years"),
    enabled,
  });
  const assetsQ = useQuery({
    queryKey: ["fixed-assets", activeTenantId],
    queryFn: () => erpGet<FixedAssetRecord[]>(accessToken!, "/api/v1/accounting/fixed-assets"),
    enabled,
  });
  const custsQ = useQuery({
    queryKey: ["custs-acc", activeTenantId],
    queryFn: () => erpGet<Paginated<CustomerItem>>(accessToken!, "/api/v1/customers?page_size=100"),
    enabled: enabled && tab === "ar",
  });
  const suppsQ = useQuery({
    queryKey: ["supps-acc", activeTenantId],
    queryFn: () => erpGet<Paginated<SupplierItem>>(accessToken!, "/api/v1/suppliers?page_size=100"),
    enabled: enabled && tab === "ap",
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to open Accounting &amp; Finance.</p>;
  }

  const cardStyle = {
    backgroundColor: "var(--brand-card, var(--tenant-surface))",
    borderColor: "var(--tenant-border)",
  };
  const inputCls = "rounded border px-3 py-2 text-xs";
  const inputStyle = { borderColor: "var(--tenant-border)", backgroundColor: "transparent" };

  const runAction = async (fn: () => Promise<void>, okMsg: string) => {
    setNotice(null);
    try {
      await fn();
      setNotice({ kind: "ok", text: okMsg });
    } catch (err) {
      setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Action failed." });
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold">Accounting &amp; Finance</h2>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
            Immutable double-entry ledger, AR/AP aging, bank reconciliation, fiscal periods &amp; fixed assets.
          </p>
        </div>
        {tbQ.data ? (
          <div className="inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium" style={cardStyle}>
            <ShieldCheck className="h-3.5 w-3.5" style={{ color: tbQ.data.is_balanced ? "var(--status-ok)" : "var(--status-error)" }} />
            <span>Trial Balance: {tbQ.data.is_balanced ? "Balanced" : "Imbalanced"}</span>
          </div>
        ) : null}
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

      <div className="flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setTab(t.key)}
            className="rounded-lg border px-3 py-1.5 text-xs font-medium"
            style={{
              borderColor: tab === t.key ? "var(--brand-primary, var(--tenant-primary))" : "var(--tenant-border)",
              backgroundColor: tab === t.key ? "var(--brand-button-bg, var(--tenant-primary))" : "transparent",
              color: tab === t.key ? "var(--brand-button-text, var(--tenant-primary-foreground))" : "var(--tenant-text)",
            }}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "overview" ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl border p-4" style={cardStyle}>
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>Total Posted Debits</p>
            <p className="mt-1 text-xl font-bold">{tbQ.data?.total_debit ?? "0.0000"}</p>
          </div>
          <div className="rounded-xl border p-4" style={cardStyle}>
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>Total Posted Credits</p>
            <p className="mt-1 text-xl font-bold">{tbQ.data?.total_credit ?? "0.0000"}</p>
          </div>
          <div className="rounded-xl border p-4" style={cardStyle}>
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>Accounts Receivable</p>
            <p className="mt-1 text-xl font-bold">{arAgingQ.data?.total_receivable ?? "0.0000"}</p>
          </div>
          <div className="rounded-xl border p-4" style={cardStyle}>
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>Accounts Payable</p>
            <p className="mt-1 text-xl font-bold">{apAgingQ.data?.total_payable ?? "0.0000"}</p>
          </div>
          <div className="rounded-xl border p-4 sm:col-span-2 lg:col-span-4" style={cardStyle}>
            <div className="flex items-center gap-2 text-sm font-semibold">
              <BookOpen className="h-4 w-4" /> Quick Summary
            </div>
            <p className="mt-2 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              Chart of Accounts: {accountsQ.data?.length ?? 0} · Journal Entries: {journalsQ.data?.total ?? 0} · Bank Accounts: {banksQ.data?.length ?? 0} · Cash Accounts: {cashQ.data?.length ?? 0} · Fixed Assets: {assetsQ.data?.length ?? 0}
            </p>
          </div>
        </div>
      ) : null}

      {tab === "coa" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-5" style={cardStyle}>
            <input placeholder="Code (e.g. 5900)" value={accCode} onChange={(e) => setAccCode(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Account Name" value={accName} onChange={(e) => setAccName(e.target.value)} className={inputCls} style={inputStyle} />
            <select value={accType} onChange={(e) => setAccType(e.target.value)} className={inputCls} style={inputStyle}>
              <option value="asset">Asset</option>
              <option value="liability">Liability</option>
              <option value="equity">Equity</option>
              <option value="revenue">Revenue</option>
              <option value="expense">Expense</option>
            </select>
            <button
              type="button"
              disabled={!accCode || !accName}
              onClick={() =>
                void runAction(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/accounting/accounts", {
                    code: accCode,
                    name: accName,
                    account_type: accType,
                  });
                  setAccCode("");
                  setAccName("");
                  await accountsQ.refetch();
                }, "Account created.")
              }
              className="inline-flex items-center justify-center gap-1 rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              <Plus className="h-3.5 w-3.5" /> Add Account
            </button>
            <div className="flex gap-1.5">
              <select value={template} onChange={(e) => setTemplate(e.target.value)} className={`${inputCls} flex-1`} style={inputStyle}>
                <option value="standard">Standard</option>
                <option value="retail">Retail</option>
                <option value="wholesale">Wholesale</option>
                <option value="manufacturing">Manufacturing</option>
                <option value="restaurant">Restaurant</option>
                <option value="service">Service</option>
              </select>
              <button
                type="button"
                onClick={() =>
                  void runAction(async () => {
                    await erpSend(accessToken, "POST", "/api/v1/accounting/accounts/seed-template", { template });
                    await accountsQ.refetch();
                  }, `Seeded ${template} CoA template.`)
                }
                className="rounded border px-2 py-1 text-xs"
                style={{ borderColor: "var(--tenant-border)" }}
              >
                Seed
              </button>
            </div>
          </div>

          <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
            <table className="w-full min-w-[600px] text-left text-xs">
              <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
                <tr><th className="p-3">Code</th><th className="p-3">Name</th><th className="p-3">Type</th><th className="p-3">Normal</th><th className="p-3">Status</th></tr>
              </thead>
              <tbody>
                {(accountsQ.data ?? []).map((a) => (
                  <tr key={a.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-3 font-mono font-semibold">{a.code}</td>
                    <td className="p-3">{a.name}</td>
                    <td className="p-3 capitalize">{a.account_type}</td>
                    <td className="p-3 capitalize">{a.normal_balance}</td>
                    <td className="p-3">{a.is_active ? "Active" : "Inactive"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {tab === "journals" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-5" style={cardStyle}>
            <input placeholder="Description *" value={jDesc} onChange={(e) => setJDesc(e.target.value)} className={inputCls} style={inputStyle} />
            <select value={jDrAcc} onChange={(e) => setJDrAcc(e.target.value)} className={inputCls} style={inputStyle}>
              <option value="">Debit Account *</option>
              {(accountsQ.data ?? []).map((a) => (
                <option key={a.id} value={a.id}>{a.code} — {a.name}</option>
              ))}
            </select>
            <select value={jCrAcc} onChange={(e) => setJCrAcc(e.target.value)} className={inputCls} style={inputStyle}>
              <option value="">Credit Account *</option>
              {(accountsQ.data ?? []).map((a) => (
                <option key={a.id} value={a.id}>{a.code} — {a.name}</option>
              ))}
            </select>
            <input placeholder="Amount *" value={jAmt} onChange={(e) => setJAmt(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              disabled={!jDesc || !jDrAcc || !jCrAcc || !jAmt}
              onClick={() =>
                void runAction(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/accounting/journals", {
                    description: jDesc,
                    post_immediately: true,
                    lines: [
                      { account_id: jDrAcc, debit: jAmt, credit: "0" },
                      { account_id: jCrAcc, debit: "0", credit: jAmt },
                    ],
                  });
                  setJDesc("");
                  setJAmt("");
                  await Promise.all([journalsQ.refetch(), tbQ.refetch()]);
                }, "Balanced journal entry posted.")
              }
              className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Post Journal
            </button>
          </div>

          <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
            <table className="w-full min-w-[700px] text-left text-xs">
              <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
                <tr><th className="p-3">Number</th><th className="p-3">Date</th><th className="p-3">Source</th><th className="p-3">Description</th><th className="p-3">Debit</th><th className="p-3">Credit</th><th className="p-3">Status</th><th className="p-3">Actions</th></tr>
              </thead>
              <tbody>
                {(journalsQ.data?.items ?? []).map((j) => (
                  <tr key={j.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-3 font-mono font-semibold">{j.journal_number}</td>
                    <td className="p-3">{j.entry_date}</td>
                    <td className="p-3 capitalize">{j.source_module}</td>
                    <td className="p-3">{j.description}</td>
                    <td className="p-3 font-mono">{j.total_debit}</td>
                    <td className="p-3 font-mono">{j.total_credit}</td>
                    <td className="p-3 capitalize">{j.status}</td>
                    <td className="p-3">
                      {j.status === "posted" ? (
                        <button
                          type="button"
                          onClick={() =>
                            void runAction(async () => {
                              await erpSend(accessToken, "POST", `/api/v1/accounting/journals/${j.id}/reverse`, { reason: "Manual reversal" });
                              await Promise.all([journalsQ.refetch(), tbQ.refetch()]);
                            }, `Reversed ${j.journal_number}.`)
                          }
                          className="inline-flex items-center gap-1 rounded border px-2 py-1"
                          style={{ borderColor: "var(--tenant-border)" }}
                        >
                          <RotateCcw className="h-3 w-3" /> Reverse
                        </button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {tab === "ar" ? (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-5">
            {Object.entries(arAgingQ.data?.buckets ?? {}).map(([bucket, val]) => (
              <div key={bucket} className="rounded-xl border p-3" style={cardStyle}>
                <p className="text-[11px] uppercase" style={{ color: "var(--tenant-text-muted)" }}>{bucket.replace("_", "-")}</p>
                <p className="mt-1 font-mono text-sm font-bold">{val}</p>
              </div>
            ))}
          </div>
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-3" style={cardStyle}>
            <select value={cpCustId} onChange={(e) => setCpCustId(e.target.value)} className={inputCls} style={inputStyle}>
              <option value="">Select Customer *</option>
              {(custsQ.data?.items ?? []).map((c) => (
                <option key={c.id} value={c.id}>{c.full_name}</option>
              ))}
            </select>
            <input placeholder="Payment Amount *" value={cpAmt} onChange={(e) => setCpAmt(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              disabled={!cpCustId || !cpAmt}
              onClick={() =>
                void runAction(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/accounting/customer-payments", {
                    customer_id: cpCustId,
                    amount: cpAmt,
                    allow_advance: true,
                  });
                  setCpAmt("");
                  await Promise.all([arAgingQ.refetch(), journalsQ.refetch(), tbQ.refetch()]);
                }, "Customer payment recorded & posted to GL.")
              }
              className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Record Customer Receipt
            </button>
          </div>
        </div>
      ) : null}

      {tab === "ap" ? (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-5">
            {Object.entries(apAgingQ.data?.buckets ?? {}).map(([bucket, val]) => (
              <div key={bucket} className="rounded-xl border p-3" style={cardStyle}>
                <p className="text-[11px] uppercase" style={{ color: "var(--tenant-text-muted)" }}>{bucket.replace("_", "-")}</p>
                <p className="mt-1 font-mono text-sm font-bold">{val}</p>
              </div>
            ))}
          </div>
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-3" style={cardStyle}>
            <select value={spSuppId} onChange={(e) => setSpSuppId(e.target.value)} className={inputCls} style={inputStyle}>
              <option value="">Select Supplier *</option>
              {(suppsQ.data?.items ?? []).map((s) => (
                <option key={s.id} value={s.id}>{s.business_name}</option>
              ))}
            </select>
            <input placeholder="Payment Amount *" value={spAmt} onChange={(e) => setSpAmt(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              disabled={!spSuppId || !spAmt}
              onClick={() =>
                void runAction(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/accounting/supplier-payments", {
                    supplier_id: spSuppId,
                    amount: spAmt,
                    allow_advance: true,
                  });
                  setSpAmt("");
                  await Promise.all([apAgingQ.refetch(), journalsQ.refetch(), tbQ.refetch()]);
                }, "Supplier payment recorded & posted to GL.")
              }
              className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Record Supplier Payment
            </button>
          </div>
        </div>
      ) : null}

      {tab === "banking" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-4" style={cardStyle}>
            <input placeholder="Code (e.g. NABIL-01)" value={bankCode} onChange={(e) => setBankCode(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Bank Name" value={bankName} onChange={(e) => setBankName(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Account Name" value={bankAccName} onChange={(e) => setBankAccName(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              disabled={!bankCode || !bankName || !bankAccName}
              onClick={() =>
                void runAction(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/accounting/bank-accounts", {
                    account_code: bankCode,
                    bank_name: bankName,
                    account_name: bankAccName,
                  });
                  setBankCode("");
                  setBankName("");
                  setBankAccName("");
                  await banksQ.refetch();
                }, "Bank account added.")
              }
              className="inline-flex items-center justify-center gap-1 rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              <Landmark className="h-3.5 w-3.5" /> Add Bank
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {(banksQ.data ?? []).map((b) => (
              <div key={b.id} className="rounded-xl border p-4" style={cardStyle}>
                <p className="text-xs font-mono" style={{ color: "var(--tenant-text-muted)" }}>{b.account_code}</p>
                <p className="text-sm font-semibold">{b.bank_name} — {b.account_name}</p>
                <p className="mt-1 text-lg font-bold">{b.currency} {b.current_balance}</p>
              </div>
            ))}
          </div>

          <div className="space-y-2 rounded-xl border p-4" style={cardStyle}>
            <p className="text-sm font-semibold">Bank Reconciliation (CSV Import)</p>
            <div className="grid gap-2 sm:grid-cols-3">
              <select value={recBankId} onChange={(e) => setRecBankId(e.target.value)} className={inputCls} style={inputStyle}>
                <option value="">Select Bank Account *</option>
                {(banksQ.data ?? []).map((b) => (
                  <option key={b.id} value={b.id}>{b.bank_name} ({b.account_code})</option>
                ))}
              </select>
              <input placeholder="Statement Ending Balance" value={recBalance} onChange={(e) => setRecBalance(e.target.value)} className={inputCls} style={inputStyle} />
              <button
                type="button"
                disabled={!recBankId}
                onClick={() =>
                  void runAction(async () => {
                    await erpSend(accessToken, "POST", "/api/v1/accounting/bank-reconciliation", {
                      bank_account_id: recBankId,
                      statement_date: new Date().toISOString().slice(0, 10),
                      statement_ending_balance: recBalance,
                      csv_content: recCsv || undefined,
                    });
                    setRecCsv("");
                    await recsQ.refetch();
                  }, "Bank reconciliation processed.")
                }
                className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
                style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
              >
                Reconcile Statement
              </button>
            </div>
            <textarea
              rows={3}
              placeholder="Optional CSV: date,description,reference,amount"
              value={recCsv}
              onChange={(e) => setRecCsv(e.target.value)}
              className={`w-full ${inputCls}`}
              style={inputStyle}
            />
          </div>
        </div>
      ) : null}

      {tab === "fiscal" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-5" style={cardStyle}>
            <input placeholder="FY Name (e.g. 2083/84)" value={fyName} onChange={(e) => setFyName(e.target.value)} className={inputCls} style={inputStyle} />
            <input type="date" value={fyStart} onChange={(e) => setFyStart(e.target.value)} className={inputCls} style={inputStyle} />
            <input type="date" value={fyEnd} onChange={(e) => setFyEnd(e.target.value)} className={inputCls} style={inputStyle} />
            <select value={fyCal} onChange={(e) => setFyCal(e.target.value)} className={inputCls} style={inputStyle}>
              <option value="nepal_bs">Nepal BS Labels</option>
              <option value="gregorian">Gregorian</option>
            </select>
            <button
              type="button"
              onClick={() =>
                void runAction(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/accounting/fiscal-years", {
                    name: fyName,
                    start_date: fyStart,
                    end_date: fyEnd,
                    calendar_type: fyCal,
                  });
                  await fysQ.refetch();
                }, "Fiscal year created.")
              }
              className="rounded-lg px-3 py-2 text-xs font-semibold"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Create FY
            </button>
          </div>
          {(fysQ.data ?? []).map((fy) => (
            <div key={fy.id} className="rounded-xl border p-4" style={cardStyle}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="font-semibold">{fy.name} <span className="text-xs uppercase" style={{ color: "var(--tenant-text-muted)" }}>({fy.status})</span></p>
                  <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>{fy.start_date} → {fy.end_date}</p>
                </div>
                {fy.status === "open" ? (
                  <button
                    type="button"
                    onClick={() =>
                      void runAction(async () => {
                        await erpSend(accessToken, "POST", `/api/v1/accounting/fiscal-years/${fy.id}/close`, {});
                        await fysQ.refetch();
                      }, `Closed fiscal year ${fy.name}.`)
                    }
                    className="rounded border px-3 py-1 text-xs font-medium"
                    style={{ borderColor: "var(--tenant-border)" }}
                  >
                    Close Fiscal Year
                  </button>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      ) : null}

      {tab === "assets" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-5" style={cardStyle}>
            <input placeholder="Asset Code" value={faCode} onChange={(e) => setFaCode(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Asset Name" value={faName} onChange={(e) => setFaName(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Acquisition Cost" value={faCost} onChange={(e) => setFaCost(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Life (months)" value={faLife} onChange={(e) => setFaLife(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              disabled={!faCode || !faName || !faCost}
              onClick={() =>
                void runAction(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/accounting/fixed-assets", {
                    asset_code: faCode,
                    name: faName,
                    acquisition_date: new Date().toISOString().slice(0, 10),
                    acquisition_cost: faCost,
                    useful_life_months: Number(faLife) || 60,
                  });
                  setFaCode("");
                  setFaName("");
                  setFaCost("");
                  await assetsQ.refetch();
                }, "Fixed asset registered.")
              }
              className="inline-flex items-center justify-center gap-1 rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              <Building className="h-3.5 w-3.5" /> Register
            </button>
          </div>
          <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
            <table className="w-full min-w-[650px] text-left text-xs">
              <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
                <tr><th className="p-3">Code</th><th className="p-3">Name</th><th className="p-3">Cost</th><th className="p-3">Accum Dep</th><th className="p-3">Book Value</th><th className="p-3">Status</th><th className="p-3">Action</th></tr>
              </thead>
              <tbody>
                {(assetsQ.data ?? []).map((a) => (
                  <tr key={a.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-3 font-mono font-semibold">{a.asset_code}</td>
                    <td className="p-3">{a.name}</td>
                    <td className="p-3 font-mono">{a.acquisition_cost}</td>
                    <td className="p-3 font-mono">{a.accumulated_depreciation}</td>
                    <td className="p-3 font-mono">{a.book_value}</td>
                    <td className="p-3 capitalize">{a.status}</td>
                    <td className="p-3">
                      {a.status === "active" ? (
                        <button
                          type="button"
                          onClick={() =>
                            void runAction(async () => {
                              await erpSend(accessToken, "POST", `/api/v1/accounting/fixed-assets/${a.id}/depreciate`, {});
                              await assetsQ.refetch();
                            }, `Posted depreciation for ${a.asset_code}.`)
                          }
                          className="rounded border px-2 py-1"
                          style={{ borderColor: "var(--tenant-border)" }}
                        >
                          Depreciate
                        </button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </div>
  );
}
