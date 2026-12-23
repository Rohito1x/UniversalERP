"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarCheck, Download, Plus, Users } from "lucide-react";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpOpenBlob, erpSend } from "@/services/erp-api";

type Tab = "overview" | "employees" | "org" | "attendance" | "leave" | "recruitment" | "ess";

const TABS: Array<{ key: Tab; label: string }> = [
  { key: "overview", label: "Dashboard" },
  { key: "employees", label: "Employees" },
  { key: "org", label: "Departments" },
  { key: "attendance", label: "Attendance & Shifts" },
  { key: "leave", label: "Leave" },
  { key: "recruitment", label: "Recruitment" },
  { key: "ess", label: "Self-Service" },
];

export default function HrPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [tab, setTab] = useState<Tab>("overview");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const [empName, setEmpName] = useState("");
  const [empEmail, setEmpEmail] = useState("");
  const [empSalary, setEmpSalary] = useState("50000");
  const [deptCode, setDeptCode] = useState("");
  const [deptName, setDeptName] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [ltCode, setLtCode] = useState("");
  const [ltName, setLtName] = useState("");

  const enabled = Boolean(accessToken && activeTenantId);
  const dashQ = useQuery({
    queryKey: ["hr-dash", activeTenantId],
    queryFn: () => erpGet<Record<string, unknown>>(accessToken!, "/api/v1/hr/dashboard"),
    enabled,
  });
  const empsQ = useQuery({
    queryKey: ["hr-emps", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; employee_code: string; full_name: string; employment_type: string; basic_salary: string; status: string }>>(
        accessToken!,
        "/api/v1/hr/employees",
      ),
    enabled,
  });
  const deptsQ = useQuery({
    queryKey: ["hr-depts", activeTenantId],
    queryFn: () => erpGet<Array<{ id: string; code: string; name: string }>>(accessToken!, "/api/v1/hr/departments"),
    enabled,
  });
  const attQ = useQuery({
    queryKey: ["hr-att", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; attendance_date: string; worked_hours: string; overtime_hours: string; late_minutes: number; status: string }>>(
        accessToken!,
        "/api/v1/hr/attendance",
      ),
    enabled: enabled && tab === "attendance",
  });
  const leavesQ = useQuery({
    queryKey: ["hr-leaves", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; start_date: string; end_date: string; total_days: string; status: string; reason: string }>>(
        accessToken!,
        "/api/v1/hr/leaves",
      ),
    enabled: enabled && tab === "leave",
  });
  const notifQ = useQuery({
    queryKey: ["hr-notif", activeTenantId],
    queryFn: () => erpGet<Array<{ id: string; title: string; message: string }>>(accessToken!, "/api/v1/hr/me/notifications"),
    enabled: enabled && tab === "ess",
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to open HR &amp; Workforce.</p>;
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
          <h2 className="flex items-center gap-2 text-2xl font-bold">
            <Users className="h-6 w-6" /> HR &amp; Workforce Management
          </h2>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
            Employees, departments, overnight shifts, attendance, leave approvals, recruitment &amp; self-service.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void erpOpenBlob(accessToken, "/api/v1/hr/reports/employees-export", "employees.csv")}
          className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium"
          style={cardStyle}
        >
          <Download className="h-3.5 w-3.5" /> Export CSV
        </button>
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
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          {Object.entries(dashQ.data ?? {}).map(([k, v]) => (
            <div key={k} className="rounded-xl border p-4" style={cardStyle}>
              <p className="text-xs capitalize" style={{ color: "var(--tenant-text-muted)" }}>{k.replace(/_/g, " ")}</p>
              <p className="mt-1 text-xl font-bold">{String(v ?? 0)}</p>
            </div>
          ))}
        </div>
      ) : null}

      {tab === "employees" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-4" style={cardStyle}>
            <input placeholder="Full Name *" value={empName} onChange={(e) => setEmpName(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Work Email" value={empEmail} onChange={(e) => setEmpEmail(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Basic Salary" value={empSalary} onChange={(e) => setEmpSalary(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              disabled={!empName}
              onClick={() =>
                void run(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/hr/employees", {
                    full_name: empName,
                    work_email: empEmail || undefined,
                    basic_salary: empSalary,
                  });
                  setEmpName("");
                  setEmpEmail("");
                  await Promise.all([empsQ.refetch(), dashQ.refetch()]);
                }, "Employee registered with sequential ID.")
              }
              className="inline-flex items-center justify-center gap-1 rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              <Plus className="h-3.5 w-3.5" /> Add Employee
            </button>
          </div>
          <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
            <table className="w-full min-w-[600px] text-left text-xs">
              <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
                <tr><th className="p-3">Code</th><th className="p-3">Name</th><th className="p-3">Type</th><th className="p-3">Basic Salary</th><th className="p-3">Status</th></tr>
              </thead>
              <tbody>
                {(empsQ.data ?? []).map((e) => (
                  <tr key={e.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-3 font-mono font-semibold">{e.employee_code}</td>
                    <td className="p-3">{e.full_name}</td>
                    <td className="p-3 capitalize">{e.employment_type.replace("_", " ")}</td>
                    <td className="p-3 font-mono">{e.basic_salary}</td>
                    <td className="p-3 capitalize">{e.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {tab === "org" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-3" style={cardStyle}>
            <input placeholder="Dept Code (e.g. ENG)" value={deptCode} onChange={(e) => setDeptCode(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Department Name" value={deptName} onChange={(e) => setDeptName(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              disabled={!deptCode || !deptName}
              onClick={() =>
                void run(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/hr/departments", { code: deptCode, name: deptName });
                  setDeptCode("");
                  setDeptName("");
                  await deptsQ.refetch();
                }, "Department created.")
              }
              className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Add Department
            </button>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            {(deptsQ.data ?? []).map((d) => (
              <div key={d.id} className="rounded-xl border p-4" style={cardStyle}>
                <p className="font-mono text-xs" style={{ color: "var(--tenant-text-muted)" }}>{d.code}</p>
                <p className="font-semibold">{d.name}</p>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {tab === "attendance" ? (
        <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
          <div className="flex items-center gap-2 border-b p-3 text-sm font-semibold" style={{ borderColor: "var(--tenant-border)" }}>
            <CalendarCheck className="h-4 w-4" /> Recent Attendance Logs ({attQ.data?.length ?? 0})
          </div>
          <table className="w-full text-left text-xs">
            <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
              <tr><th className="p-3">Date</th><th className="p-3">Worked (h)</th><th className="p-3">Overtime (h)</th><th className="p-3">Late (m)</th><th className="p-3">Status</th></tr>
            </thead>
            <tbody>
              {(attQ.data ?? []).map((a) => (
                <tr key={a.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                  <td className="p-3 font-mono">{a.attendance_date}</td>
                  <td className="p-3 font-mono">{a.worked_hours}</td>
                  <td className="p-3 font-mono">{a.overtime_hours}</td>
                  <td className="p-3 font-mono">{a.late_minutes}</td>
                  <td className="p-3 capitalize">{a.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {tab === "leave" ? (
        <div className="space-y-4">
          <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-3" style={cardStyle}>
            <input placeholder="Leave Code (e.g. ANNUAL)" value={ltCode} onChange={(e) => setLtCode(e.target.value)} className={inputCls} style={inputStyle} />
            <input placeholder="Leave Name" value={ltName} onChange={(e) => setLtName(e.target.value)} className={inputCls} style={inputStyle} />
            <button
              type="button"
              disabled={!ltCode || !ltName}
              onClick={() =>
                void run(async () => {
                  await erpSend(accessToken, "POST", "/api/v1/hr/leave-types", { code: ltCode, name: ltName });
                  setLtCode("");
                  setLtName("");
                }, "Leave type added.")
              }
              className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
              style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
            >
              Add Leave Type
            </button>
          </div>
          <div className="overflow-x-auto rounded-xl border" style={cardStyle}>
            <table className="w-full text-left text-xs">
              <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
                <tr><th className="p-3">Dates</th><th className="p-3">Days</th><th className="p-3">Reason</th><th className="p-3">Status</th><th className="p-3">Action</th></tr>
              </thead>
              <tbody>
                {(leavesQ.data ?? []).map((l) => (
                  <tr key={l.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                    <td className="p-3 font-mono">{l.start_date} → {l.end_date}</td>
                    <td className="p-3">{l.total_days}</td>
                    <td className="p-3">{l.reason}</td>
                    <td className="p-3 capitalize">{l.status}</td>
                    <td className="flex gap-1.5 p-3">
                      {l.status === "pending" ? (
                        <>
                          <button type="button" onClick={() => void run(async () => { await erpSend(accessToken, "POST", `/api/v1/hr/leaves/${l.id}/decide`, { decision: "approved" }); await leavesQ.refetch(); }, "Leave approved.")} className="rounded border px-2 py-1">Approve</button>
                          <button type="button" onClick={() => void run(async () => { await erpSend(accessToken, "POST", `/api/v1/hr/leaves/${l.id}/decide`, { decision: "rejected" }); await leavesQ.refetch(); }, "Leave rejected.")} className="rounded border px-2 py-1">Reject</button>
                        </>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {tab === "recruitment" ? (
        <div className="grid gap-2 rounded-xl border p-4 sm:grid-cols-2" style={cardStyle}>
          <input placeholder="Job Position Title *" value={jobTitle} onChange={(e) => setJobTitle(e.target.value)} className={inputCls} style={inputStyle} />
          <button
            type="button"
            disabled={!jobTitle}
            onClick={() =>
              void run(async () => {
                await erpSend(accessToken, "POST", "/api/v1/hr/jobs", { title: jobTitle, openings: 1 });
                setJobTitle("");
                await dashQ.refetch();
              }, "Open job position created.")
            }
            className="rounded-lg px-3 py-2 text-xs font-semibold disabled:opacity-50"
            style={{ backgroundColor: "var(--brand-button-bg, var(--tenant-primary))", color: "var(--brand-button-text, var(--tenant-primary-foreground))" }}
          >
            Create Job Opening
          </button>
        </div>
      ) : null}

      {tab === "ess" ? (
        <div className="rounded-xl border p-4" style={cardStyle}>
          <p className="mb-2 text-sm font-semibold">My Notifications ({notifQ.data?.length ?? 0})</p>
          {(notifQ.data ?? []).length === 0 ? (
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>No notifications yet.</p>
          ) : (
            <div className="space-y-2">
              {(notifQ.data ?? []).map((n) => (
                <div key={n.id} className="rounded border p-3 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                  <p className="font-semibold">{n.title}</p>
                  <p style={{ color: "var(--tenant-text-muted)" }}>{n.message}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}
