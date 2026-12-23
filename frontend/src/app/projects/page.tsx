"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckSquare, Clock, Download, FolderKanban, Plus, Wallet } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpOpenBlob, erpSend } from "@/services/erp-api";

type Tab = "dashboard" | "projects" | "tasks" | "time" | "budgets";

const TABS: Array<{ key: Tab; label: string }> = [
  { key: "dashboard", label: "Dashboard" },
  { key: "projects", label: "Projects" },
  { key: "tasks", label: "Tasks & Kanban" },
  { key: "time", label: "Time & Timesheets" },
  { key: "budgets", label: "Budgets & Costs" },
];

export default function ProjectsPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [tab, setTab] = useState<Tab>("dashboard");
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const [projName, setProjName] = useState("");
  const [projBudget, setProjBudget] = useState("100000");
  const [taskTitle, setTaskTitle] = useState("");
  const [costDesc, setCostDesc] = useState("");
  const [costAmt, setCostAmt] = useState("5000");

  const enabled = Boolean(accessToken && activeTenantId);

  const dashQ = useQuery({
    queryKey: ["pm-dash", activeTenantId],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, "/api/v1/projects/dashboard"),
    enabled,
  });
  const projsQ = useQuery({
    queryKey: ["pm-projs", activeTenantId],
    queryFn: () =>
      erpGet<
        Array<{
          id: string;
          project_code: string;
          name: string;
          status: string;
          priority: string;
          budget_total: string;
          progress_percent: string;
        }>
      >(accessToken!, "/api/v1/projects"),
    enabled,
  });
  const activeProjId = selectedProjectId || projsQ.data?.[0]?.id || "";
  const tasksQ = useQuery({
    queryKey: ["pm-tasks", activeTenantId, activeProjId],
    queryFn: () =>
      erpGet<
        Array<{
          id: string;
          task_code: string;
          title: string;
          status: string;
          priority: string;
          completion_percent: string;
        }>
      >(accessToken!, `/api/v1/projects/${activeProjId}/tasks`),
    enabled: enabled && Boolean(activeProjId) && tab === "tasks",
  });
  const timeQ = useQuery({
    queryKey: ["pm-time", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; project_id: string; duration_hours: string; is_running: boolean; is_billable: boolean }>>(
        accessToken!,
        "/api/v1/projects/time",
      ),
    enabled: enabled && tab === "time",
  });
  const budgetQ = useQuery({
    queryKey: ["pm-budget", activeTenantId, activeProjId],
    queryFn: () =>
      erpGet<Record<string, unknown>>(accessToken!, `/api/v1/projects/${activeProjId}/budget`),
    enabled: enabled && Boolean(activeProjId) && tab === "budgets",
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to open Project Management.</p>;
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

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Project Management</h1>
          <p className="text-xs opacity-75">
            Projects, DAG-safe tasks, Kanban, milestones, timers, timesheets &amp; budget tracking.
          </p>
        </div>
        <button
          type="button"
          onClick={() => erpOpenBlob(accessToken, "/api/v1/projects/reports/export-csv", "projects.csv")}
          className="inline-flex items-center gap-1 rounded border px-3 py-1.5 text-xs"
          style={cardStyle}
        >
          <Download className="h-3.5 w-3.5" /> Export CSV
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
            { label: "Total Projects", val: String(dashQ.data?.total_projects ?? 0), icon: FolderKanban },
            { label: "Pending Tasks", val: String(dashQ.data?.pending_tasks ?? 0), icon: CheckSquare },
            { label: "Overdue Tasks", val: String(dashQ.data?.overdue_tasks ?? 0), icon: Clock },
            { label: "Budget Allocated", val: `NPR ${String(dashQ.data?.allocated ?? "0.00")}`, icon: Wallet },
            { label: "Actual Cost", val: `NPR ${String(dashQ.data?.spent ?? "0.00")}`, icon: Wallet },
            { label: "Budget Variance", val: `NPR ${String(dashQ.data?.variance ?? "0.00")}`, icon: Wallet },
            { label: "Delayed Projects", val: String(dashQ.data?.delayed_projects ?? 0), icon: Clock },
            { label: "Utilization", val: `${String(dashQ.data?.utilization_percent ?? "0")}%`, icon: FolderKanban },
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

      {tab === "projects" && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 rounded-lg border p-4" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="Project name" value={projName} onChange={(e) => setProjName(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="Budget (NPR)" value={projBudget} onChange={(e) => setProjBudget(e.target.value)} />
            <button
              type="button"
              onClick={() =>
                run(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/projects", {
                    name: projName,
                    budget_total: projBudget || "0",
                  });
                  setProjName("");
                  await projsQ.refetch();
                  await dashQ.refetch();
                }, "Project created.")
              }
              className="inline-flex items-center gap-1 rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              <Plus className="h-3.5 w-3.5" /> New Project
            </button>
          </div>
          <div className="overflow-x-auto rounded-lg border" style={cardStyle}>
            <table className="w-full text-left text-xs">
              <thead className="border-b opacity-70" style={{ borderColor: "var(--tenant-border)" }}>
                <tr>
                  <th className="p-2">Code</th>
                  <th className="p-2">Name</th>
                  <th className="p-2">Status</th>
                  <th className="p-2">Budget</th>
                  <th className="p-2">Progress</th>
                </tr>
              </thead>
              <tbody>
                {(projsQ.data ?? []).map((p) => (
                  <tr
                    key={p.id}
                    onClick={() => setSelectedProjectId(p.id)}
                    className="cursor-pointer border-b last:border-b-0 hover:bg-black/5"
                    style={{ borderColor: "var(--tenant-border)" }}
                  >
                    <td className="p-2 font-mono">{p.project_code}</td>
                    <td className="p-2 font-medium">{p.name}</td>
                    <td className="p-2">{p.status}</td>
                    <td className="p-2">{p.budget_total}</td>
                    <td className="p-2">{p.progress_percent}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "tasks" && (
        <div className="space-y-4">
          {activeProjId ? (
            <>
              <div className="flex flex-wrap gap-2 rounded-lg border p-3" style={cardStyle}>
                <select className={inputCls} style={inputStyle} value={activeProjId} onChange={(e) => setSelectedProjectId(e.target.value)}>
                  {(projsQ.data ?? []).map((p) => (
                    <option key={p.id} value={p.id}>{p.project_code} — {p.name}</option>
                  ))}
                </select>
                <input className={inputCls} style={inputStyle} placeholder="Task title" value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)} />
                <button
                  type="button"
                  onClick={() =>
                    run(async () => {
                      await erpSend(accessToken, "POST", `/api/v1/projects/${activeProjId}/tasks`, { title: taskTitle });
                      setTaskTitle("");
                      await tasksQ.refetch();
                    }, "Task created.")
                  }
                  className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
                >
                  Add Task
                </button>
              </div>
              <div className="grid gap-3 md:grid-cols-3">
                {["todo", "in_progress", "completed"].map((col) => {
                  const colTasks = (tasksQ.data ?? []).filter((t) => t.status === col);
                  return (
                    <div key={col} className="rounded-lg border p-3" style={cardStyle}>
                      <div className="mb-2 text-xs font-semibold uppercase opacity-75">{col.replace("_", " ")}</div>
                      <div className="space-y-2">
                        {colTasks.map((t) => (
                          <div key={t.id} className="rounded border p-2 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                            <div className="font-mono text-[10px] opacity-60">{t.task_code}</div>
                            <div className="font-medium">{t.title}</div>
                            {col !== "completed" && (
                              <button
                                type="button"
                                onClick={() =>
                                  run(async () => {
                                    await erpSend(accessToken, "POST", `/api/v1/projects/tasks/${t.id}/status`, {
                                      status: col === "todo" ? "in_progress" : "completed",
                                    });
                                    await tasksQ.refetch();
                                    await projsQ.refetch();
                                  }, "Task moved.")
                                }
                                className="mt-1 rounded border px-2 py-0.5 text-[10px]"
                                style={inputStyle}
                              >
                                Move → {col === "todo" ? "In Progress" : "Completed"}
                              </button>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            </>
          ) : (
            <p className="text-xs opacity-70">Create a project first to manage tasks.</p>
          )}
        </div>
      )}

      {tab === "time" && (
        <div className="space-y-4">
          {activeProjId && (
            <button
              type="button"
              onClick={() =>
                run(async () => {
                  await erpSend(accessToken, "POST", `/api/v1/projects/${activeProjId}/time/start`);
                  await timeQ.refetch();
                }, "Timer started.")
              }
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              Start Timer
            </button>
          )}
          <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
            {(timeQ.data ?? []).map((e) => (
              <div key={e.id} className="flex items-center justify-between border-b py-2 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
                <span>{e.duration_hours} hrs · {e.is_running ? "Running" : "Stopped"}</span>
                {e.is_running && (
                  <button
                    type="button"
                    onClick={() =>
                      run(async () => {
                        await erpSend(accessToken, "POST", `/api/v1/projects/time/${e.id}/stop`);
                        await timeQ.refetch();
                      }, "Timer stopped.")
                    }
                    className="rounded border px-2 py-1 text-[11px]"
                    style={inputStyle}
                  >
                    Stop
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "budgets" && activeProjId && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 rounded-lg border p-4" style={cardStyle}>
            <input className={inputCls} style={inputStyle} placeholder="Cost description" value={costDesc} onChange={(e) => setCostDesc(e.target.value)} />
            <input className={inputCls} style={inputStyle} placeholder="Amount" value={costAmt} onChange={(e) => setCostAmt(e.target.value)} />
            <button
              type="button"
              onClick={() =>
                run(async () => {
                  await erpSend(accessToken, "POST", `/api/v1/projects/${activeProjId}/costs`, {
                    cost_type: "vendor",
                    description: costDesc,
                    amount: costAmt || "0",
                  });
                  setCostDesc("");
                  await budgetQ.refetch();
                  await dashQ.refetch();
                }, "Cost recorded.")
              }
              className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
            >
              Record Cost
            </button>
          </div>
          {budgetQ.data && (
            <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
              <pre className="overflow-x-auto text-[11px]">{JSON.stringify(budgetQ.data, null, 2)}</pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
