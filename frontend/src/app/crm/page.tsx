"use client";

import { useQuery } from "@tanstack/react-query";
import { Download, Kanban, LifeBuoy, Megaphone, Plus, Sparkles, Users } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpOpenBlob, erpSend } from "@/services/erp-api";

type Tab =
  | "dashboard"
  | "leads"
  | "pipeline"
  | "activities"
  | "marketing"
  | "support"
  | "kb"
  | "automation";

const TABS: Array<{ key: Tab; label: string }> = [
  { key: "dashboard", label: "Dashboard" },
  { key: "leads", label: "Leads" },
  { key: "pipeline", label: "Sales Pipeline" },
  { key: "activities", label: "Activities & Tasks" },
  { key: "marketing", label: "Marketing" },
  { key: "support", label: "Support & SLA" },
  { key: "kb", label: "Knowledge Base" },
  { key: "automation", label: "Automation & Reports" },
];

export default function CrmPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [tab, setTab] = useState<Tab>("dashboard");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const [leadName, setLeadName] = useState("");
  const [leadEmail, setLeadEmail] = useState("");
  const [leadPhone, setLeadPhone] = useState("");
  const [leadBudget, setLeadBudget] = useState("50000");

  const [pipeCode, setPipeCode] = useState("b2b");
  const [pipeName, setPipeName] = useState("B2B Sales");
  const [oppTitle, setOppTitle] = useState("");
  const [oppValue, setOppValue] = useState("100000");

  const [taskTitle, setTaskTitle] = useState("");
  const [campName, setCampName] = useState("");
  const [campBudget, setCampBudget] = useState("25000");

  const [kbTitle, setKbTitle] = useState("");
  const [kbSlug, setKbSlug] = useState("");
  const [kbContent, setKbContent] = useState("");

  const [ruleName, setRuleName] = useState("");
  const [ruleTrigger, setRuleTrigger] = useState("lead.created");
  const [ruleAction, setRuleAction] = useState("create_task");

  const enabled = Boolean(accessToken && activeTenantId);

  const dashQ = useQuery({
    queryKey: ["crm-dash", activeTenantId],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, "/api/v1/crm/dashboard"),
    enabled,
  });
  const leadsQ = useQuery({
    queryKey: ["crm-leads", activeTenantId],
    queryFn: () =>
      erpGet<
        Array<{
          id: string;
          lead_number: string;
          lead_name: string;
          email: string | null;
          phone: string | null;
          source_name: string | null;
          estimated_budget: string;
          status: string;
          score: number;
          duplicate_of_lead_id: string | null;
        }>
      >(accessToken!, "/api/v1/crm/leads"),
    enabled,
  });
  const pipesQ = useQuery({
    queryKey: ["crm-pipes", activeTenantId],
    queryFn: () =>
      erpGet<
        Array<{
          id: string;
          name: string;
          stages: Array<{ id: string; name: string; default_probability: string; is_won: boolean; is_lost: boolean }>;
        }>
      >(accessToken!, "/api/v1/crm/pipelines"),
    enabled: enabled && (tab === "pipeline" || tab === "leads"),
  });
  const oppsQ = useQuery({
    queryKey: ["crm-opps", activeTenantId],
    queryFn: () =>
      erpGet<
        Array<{
          id: string;
          opportunity_number: string;
          title: string;
          stage_id: string;
          value: string;
          weighted_value: string;
          status: string;
        }>
      >(accessToken!, "/api/v1/crm/opportunities"),
    enabled: enabled && tab === "pipeline",
  });
  const tasksQ = useQuery({
    queryKey: ["crm-tasks", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; title: string; priority: string; status: string }>>(
        accessToken!,
        "/api/v1/crm/tasks",
      ),
    enabled: enabled && tab === "activities",
  });
  const campsQ = useQuery({
    queryKey: ["crm-camps", activeTenantId],
    queryFn: () =>
      erpGet<
        Array<{
          id: string;
          name: string;
          campaign_type: string;
          budget: string;
          leads_generated: number;
          attributed_revenue: string;
          roi_percent: string;
        }>
      >(accessToken!, "/api/v1/crm/campaigns"),
    enabled: enabled && tab === "marketing",
  });
  const ticketsQ = useQuery({
    queryKey: ["crm-tickets", activeTenantId],
    queryFn: () =>
      erpGet<
        Array<{
          id: string;
          ticket_number: string;
          subject: string;
          priority: string;
          status: string;
          sla_breached: boolean;
        }>
      >(accessToken!, "/api/v1/crm/tickets"),
    enabled: enabled && tab === "support",
  });
  const kbQ = useQuery({
    queryKey: ["crm-kb", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; title: string; slug: string; visibility: string; status: string }>>(
        accessToken!,
        "/api/v1/crm/kb/articles",
      ),
    enabled: enabled && tab === "kb",
  });
  const rulesQ = useQuery({
    queryKey: ["crm-rules", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; name: string; trigger_event: string; action_type: string; is_enabled: boolean }>>(
        accessToken!,
        "/api/v1/crm/automation/rules",
      ),
    enabled: enabled && tab === "automation",
  });
  const reportsQ = useQuery({
    queryKey: ["crm-reports", activeTenantId],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, "/api/v1/crm/reports/summary"),
    enabled: enabled && tab === "automation",
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to open CRM &amp; Support.</p>;
  }

  const cardStyle = {
    backgroundColor: "var(--brand-card, var(--tenant-surface))",
    borderColor: "var(--tenant-border)",
  };
  const inputCls = "rounded border px-3 py-2 text-xs";
  const inputStyle = { borderColor: "var(--tenant-border)", backgroundColor: "transparent" };

  const run = async (fn: () => Promise<void>, ok: string) => {
    setNotice(null);
    try {
      await fn();
      setNotice({ kind: "ok", text: ok });
    } catch (err) {
      setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Action failed." });
    }
  };

  const activePipe = pipesQ.data?.[0];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">CRM, Pipeline, Marketing &amp; Support</h1>
          <p className="text-xs opacity-75">
            Multi-tenant lead capture, weighted sales pipeline, Customer 360, SLA support &amp; safe automation.
          </p>
        </div>
        <button
          type="button"
          onClick={() => erpOpenBlob(accessToken, "/api/v1/crm/reports/leads-export", "crm_leads.csv")}
          className="inline-flex items-center gap-1 rounded border px-3 py-1.5 text-xs"
          style={cardStyle}
        >
          <Download className="h-3.5 w-3.5" /> Export Leads CSV
        </button>
      </div>

      {notice && (
        <div
          className={`rounded border px-3 py-2 text-xs ${
            notice.kind === "ok"
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700"
              : "border-red-500/40 bg-red-500/10 text-red-700"
          }`}
        >
          {notice.text}
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b pb-2" style={{ borderColor: "var(--tenant-border)" }}>
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setTab(t.key)}
            className={`rounded px-3 py-1.5 text-xs font-medium transition ${
              tab === t.key ? "bg-[var(--brand-primary,#2563eb)] text-white" : "opacity-80 hover:opacity-100"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "dashboard" && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            { label: "Total Leads", val: String(dashQ.data?.total_leads ?? 0), icon: Users },
            { label: "Active Opportunities", val: String(dashQ.data?.active_opportunities ?? 0), icon: Kanban },
            { label: "Pipeline Value", val: `NPR ${String(dashQ.data?.total_pipeline_value ?? "0.00")}`, icon: Sparkles },
            { label: "Expected Revenue", val: `NPR ${String(dashQ.data?.expected_revenue ?? "0.00")}`, icon: Megaphone },
            { label: "Conversion Rate", val: `${String(dashQ.data?.conversion_rate_percent ?? "0")}%`, icon: Users },
            { label: "Pending Follow-ups", val: String(dashQ.data?.pending_follow_ups ?? 0), icon: LifeBuoy },
            { label: "Upcoming Meetings", val: String(dashQ.data?.upcoming_meetings ?? 0), icon: LifeBuoy },
            { label: "Won Revenue", val: `NPR ${String(dashQ.data?.won_revenue ?? "0.00")}`, icon: Sparkles },
          ].map((kpi) => (
            <div key={kpi.label} className="rounded-lg border p-4" style={cardStyle}>
              <div className="flex items-center justify-between text-xs opacity-70">
                <span>{kpi.label}</span>
                <kpi.icon className="h-4 w-4" />
              </div>
              <div className="mt-2 text-lg font-semibold">{kpi.val}</div>
            </div>
          ))}
        </div>
      )}

      {tab === "leads" && (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-lg border p-4 sm:grid-cols-5" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="Lead name" value={leadName} onChange={(e) => setLeadName(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="Email" value={leadEmail} onChange={(e) => setLeadEmail(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="Phone (+977...)" value={leadPhone} onChange={(e) => setLeadPhone(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="Budget" value={leadBudget} onChange={(e) => setLeadBudget(e.target.value)} />
            <button
              type="button"
              onClick={() =>
                run(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/crm/leads?auto_assign=true", {
                    lead_name: leadName,
                    email: leadEmail || null,
                    phone: leadPhone || null,
                    estimated_budget: leadBudget || "0",
                  });
                  setLeadName("");
                  setLeadEmail("");
                  setLeadPhone("");
                  await leadsQ.refetch();
                  await dashQ.refetch();
                }, "Lead created.")
              }
              className="inline-flex items-center justify-center gap-1 rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs font-medium text-white"
            >
              <Plus className="h-3.5 w-3.5" /> Add Lead
            </button>
          </div>
          <div className="overflow-x-auto rounded-lg border" style={cardStyle}>
            <table className="w-full text-left text-xs">
              <thead className="border-b opacity-70" style={{ borderColor: "var(--tenant-border)" }}>
                <tr>
                  <th className="p-2">#</th>
                  <th className="p-2">Lead</th>
                  <th className="p-2">Contact</th>
                  <th className="p-2">Budget</th>
                  <th className="p-2">Score</th>
                  <th className="p-2">Status</th>
                  <th className="p-2">Action</th>
                </tr>
              </thead>
              <tbody>
                {(leadsQ.data ?? []).map((l) => (
                  <tr key={l.id} className="border-b last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-2 font-mono">{l.lead_number}</td>
                    <td className="p-2">
                      {l.lead_name}
                      {l.duplicate_of_lead_id && (
                        <span className="ml-2 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-700">Dup?</span>
                      )}
                    </td>
                    <td className="p-2">{l.email || l.phone || "—"}</td>
                    <td className="p-2">{l.estimated_budget}</td>
                    <td className="p-2 font-semibold">{l.score}</td>
                    <td className="p-2">{l.status}</td>
                    <td className="p-2">
                      {l.status !== "converted" && activePipe && (
                        <button
                          type="button"
                          onClick={() =>
                            run(async () => {
                              await erpSend(accessToken, "POST", `/api/v1/crm/leads/${l.id}/convert`, {
                                pipeline_id: activePipe.id,
                              });
                              await leadsQ.refetch();
                            }, "Lead converted to customer & opportunity.")
                          }
                          className="rounded border px-2 py-1 text-[11px]"
                          style={inputStyle}
                        >
                          Convert
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "pipeline" && (
        <div className="space-y-4">
          {!activePipe ? (
            <div className="flex flex-wrap gap-2 rounded-lg border p-4" style={cardStyle}>
              <input className={inputCls} style={inputStyle} placeholder="Code" value={pipeCode} onChange={(e) => setPipeCode(e.target.value)} />
              <input className={inputCls} style={inputStyle} placeholder="Pipeline name" value={pipeName} onChange={(e) => setPipeName(e.target.value)} />
              <button
                type="button"
                onClick={() =>
                  run(async () => {
                    await erpSend(accessToken, "POST", "/api/v1/crm/pipelines", {
                      code: pipeCode,
                      name: pipeName,
                      is_default: true,
                    });
                    await pipesQ.refetch();
                  }, "Pipeline created with 8 default stages.")
                }
                className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
              >
                Create Default Pipeline
              </button>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap gap-2 rounded-lg border p-3" style={cardStyle}>
                <input className={inputCls} style={inputStyle} placeholder="Opportunity title" value={oppTitle} onChange={(e) => setOppTitle(e.target.value)} />
                <input className={inputCls} style={inputStyle} placeholder="Value" value={oppValue} onChange={(e) => setOppValue(e.target.value)} />
                <button
                  type="button"
                  onClick={() =>
                    run(async () => {
                      await erpSend(accessToken, "POST", "/api/v1/crm/opportunities", {
                        title: oppTitle,
                        pipeline_id: activePipe.id,
                        value: oppValue || "0",
                      });
                      setOppTitle("");
                      await oppsQ.refetch();
                    }, "Opportunity added.")
                  }
                  className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
                >
                  Add Opportunity
                </button>
              </div>
              <div className="grid gap-3 overflow-x-auto md:grid-cols-4">
                {activePipe.stages.map((st) => {
                  const stageOpps = (oppsQ.data ?? []).filter((o) => o.stage_id === st.id);
                  return (
                    <div key={st.id} className="rounded-lg border p-3" style={cardStyle}>
                      <div className="mb-2 flex items-center justify-between text-xs font-semibold">
                        <span>{st.name}</span>
                        <span className="opacity-60">{st.default_probability}%</span>
                      </div>
                      <div className="space-y-2">
                        {stageOpps.map((o) => (
                          <div key={o.id} className="rounded border p-2 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                            <div className="font-medium">{o.title}</div>
                            <div className="opacity-70">Val: {o.value} · Wt: {o.weighted_value}</div>
                          </div>
                        ))}
                        {stageOpps.length === 0 && <div className="text-[11px] opacity-50">No deals</div>}
                      </div>
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </div>
      )}

      {tab === "activities" && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 rounded-lg border p-4" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="Follow-up task title" value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)} />
            <button
              type="button"
              onClick={() =>
                run(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/crm/tasks", { title: taskTitle, priority: "medium" });
                  setTaskTitle("");
                  await tasksQ.refetch();
                }, "Task created.")
              }
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              Add Task
            </button>
          </div>
          <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
            {(tasksQ.data ?? []).map((t) => (
              <div key={t.id} className="flex justify-between border-b py-2 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span>{t.title}</span>
                <span className="opacity-70">{t.priority} · {t.status}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "marketing" && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 rounded-lg border p-4" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="Campaign name" value={campName} onChange={(e) => setCampName(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="Budget" value={campBudget} onChange={(e) => setCampBudget(e.target.value)} />
            <button
              type="button"
              onClick={() =>
                run(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/crm/campaigns", {
                    name: campName,
                    campaign_type: "email",
                    budget: campBudget || "0",
                  });
                  setCampName("");
                  await campsQ.refetch();
                }, "Campaign created.")
              }
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              Create Campaign
            </button>
          </div>
          <div className="overflow-x-auto rounded-lg border" style={cardStyle}>
            <table className="w-full text-left text-xs">
              <thead className="border-b opacity-70" style={{ borderColor: "var(--tenant-border)" }}>
                <tr>
                  <th className="p-2">Campaign</th>
                  <th className="p-2">Budget</th>
                  <th className="p-2">Leads</th>
                  <th className="p-2">Revenue</th>
                  <th className="p-2">ROI %</th>
                </tr>
              </thead>
              <tbody>
                {(campsQ.data ?? []).map((c) => (
                  <tr key={c.id} className="border-b last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-2">{c.name}</td>
                    <td className="p-2">{c.budget}</td>
                    <td className="p-2">{c.leads_generated}</td>
                    <td className="p-2">{c.attributed_revenue}</td>
                    <td className="p-2">{c.roi_percent}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "support" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between rounded-lg border p-3" style={cardStyle}>
            <span className="text-xs opacity-80">Run timezone-aware SLA breach check and escalations.</span>
            <button
              type="button"
              onClick={() =>
                run(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/crm/sla/sweep");
                  await ticketsQ.refetch();
                }, "SLA breach sweep completed.")
              }
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-1.5 text-xs text-white"
            >
              Run SLA Sweep
            </button>
          </div>
          <div className="overflow-x-auto rounded-lg border" style={cardStyle}>
            <table className="w-full text-left text-xs">
              <thead className="border-b opacity-70" style={{ borderColor: "var(--tenant-border)" }}>
                <tr>
                  <th className="p-2">#</th>
                  <th className="p-2">Subject</th>
                  <th className="p-2">Priority</th>
                  <th className="p-2">Status</th>
                  <th className="p-2">SLA</th>
                </tr>
              </thead>
              <tbody>
                {(ticketsQ.data ?? []).map((t) => (
                  <tr key={t.id} className="border-b last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-2 font-mono">{t.ticket_number}</td>
                    <td className="p-2">{t.subject}</td>
                    <td className="p-2">{t.priority}</td>
                    <td className="p-2">{t.status}</td>
                    <td className="p-2">{t.sla_breached ? "Breached" : "OK"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "kb" && (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-lg border p-4 sm:grid-cols-4" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="Title" value={kbTitle} onChange={(e) => setKbTitle(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="slug-name" value={kbSlug} onChange={(e) => setKbSlug(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="Content" value={kbContent} onChange={(e) => setKbContent(e.target.value)} />
            <button
              type="button"
              onClick={() =>
                run(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/crm/kb/articles", {
                    title: kbTitle,
                    slug: kbSlug,
                    content: kbContent,
                    visibility: "public",
                  });
                  setKbTitle("");
                  setKbSlug("");
                  setKbContent("");
                  await kbQ.refetch();
                }, "Draft KB article created.")
              }
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              Add Article
            </button>
          </div>
          <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
            {(kbQ.data ?? []).map((a) => (
              <div key={a.id} className="flex items-center justify-between border-b py-2 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span>{a.title} ({a.visibility})</span>
                <div className="flex items-center gap-2">
                  <span className="opacity-70">{a.status}</span>
                  {a.status !== "published" && (
                    <button
                      type="button"
                      onClick={() =>
                        run(async () => {
                          await erpSend(accessToken, "POST", `/api/v1/crm/kb/articles/${a.id}/publish`);
                          await kbQ.refetch();
                        }, "Article published.")
                      }
                      className="rounded border px-2 py-1 text-[11px]"
                      style={inputStyle}
                    >
                      Publish
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "automation" && (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-lg border p-4 sm:grid-cols-4" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="Rule name" value={ruleName} onChange={(e) => setRuleName(e.target.value)} />
            <select className={inputCls} style={inputStyle} value={ruleTrigger} onChange={(e) => setRuleTrigger(e.target.value)}>
              <option value="lead.created">lead.created</option>
              <option value="lead.assigned">lead.assigned</option>
              <option value="opportunity.stage_changed">opportunity.stage_changed</option>
              <option value="ticket.created">ticket.created</option>
              <option value="ticket.sla_breached">ticket.sla_breached</option>
            </select>
            <select className={inputCls} style={inputStyle} value={ruleAction} onChange={(e) => setRuleAction(e.target.value)}>
              <option value="create_task">create_task</option>
              <option value="send_notification">send_notification</option>
              <option value="log_reminder">log_reminder</option>
            </select>
            <button
              type="button"
              onClick={() =>
                run(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/crm/automation/rules", {
                    name: ruleName,
                    trigger_event: ruleTrigger,
                    action_type: ruleAction,
                    action_config: { title: `Auto: ${ruleName}` },
                  });
                  setRuleName("");
                  await rulesQ.refetch();
                }, "Automation rule created.")
              }
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              Add Rule
            </button>
          </div>
          <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
            <div className="mb-2 font-semibold">Declarative Rules (No Arbitrary Code Execution)</div>
            {(rulesQ.data ?? []).map((r) => (
              <div key={r.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span>{r.name}</span>
                <span className="opacity-70">{r.trigger_event} → {r.action_type}</span>
              </div>
            ))}
          </div>
          {reportsQ.data && (
            <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
              <div className="mb-2 font-semibold">CRM Summary Report</div>
              <pre className="overflow-x-auto text-[11px] opacity-80">{JSON.stringify(reportsQ.data, null, 2)}</pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
