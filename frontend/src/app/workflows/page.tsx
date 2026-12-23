"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpSend } from "@/services/erp-api";

export default function WorkflowsPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [code, setCode] = useState("po_approval");
  const [name, setName] = useState("Purchase Order Approval");
  const [entityType, setEntityType] = useState("purchase_order");
  const [notice, setNotice] = useState<string | null>(null);

  const enabled = Boolean(accessToken && activeTenantId);
  const defsQ = useQuery({
    queryKey: ["wf-defs", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; code: string; name: string; entity_type: string }>>(
        accessToken!,
        "/api/v1/workflows/definitions",
      ),
    enabled,
  });
  const execsQ = useQuery({
    queryKey: ["wf-execs", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; entity_type: string; entity_id: string; current_stage_order: number; status: string }>>(
        accessToken!,
        "/api/v1/workflows/executions",
      ),
    enabled,
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to manage Business Workflows.</p>;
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
        <h1 className="text-2xl font-semibold">Workflow Automation &amp; Approvals</h1>
        <p className="text-xs opacity-75">Declarative multi-stage sequential/parallel approvals across ERP modules.</p>
      </div>
      {notice && <div className="rounded border px-3 py-2 text-xs">{notice}</div>}
      <div className="grid gap-2 rounded-lg border p-4 sm:grid-cols-4" style={cardStyle}>
        <input className={inputCls} style={inputStyle} placeholder="Code" value={code} onChange={(e) => setCode(e.target.value)} />
        <input className={inputCls} style={inputStyle} placeholder="Workflow name" value={name} onChange={(e) => setName(e.target.value)} />
        <input className={inputCls} style={inputStyle} placeholder="Entity type" value={entityType} onChange={(e) => setEntityType(e.target.value)} />
        <button
          type="button"
          onClick={async () => {
            setNotice(null);
            try {
              await erpSend(accessToken, "POST", "/api/v1/workflows/definitions", {
                code,
                name,
                entity_type: entityType,
                stages: [
                  { stage_order: 1, name: "Manager Review", approval_mode: "sequential", approver_role: "manager" },
                  { stage_order: 2, name: "Finance Sign-Off", approval_mode: "sequential", approver_role: "admin" },
                ],
              });
              setNotice("2-stage workflow created.");
              await defsQ.refetch();
            } catch (err) {
              setNotice(err instanceof ApiRequestError ? err.message : "Failed to create workflow.");
            }
          }}
          className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
        >
          Create Workflow
        </button>
      </div>
      <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
        <div className="mb-2 font-semibold">Workflow Definitions</div>
        {(defsQ.data ?? []).map((d) => (
          <div key={d.id} className="flex justify-between border-b py-1.5 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
            <span>{d.name} ({d.code})</span>
            <span className="opacity-70">{d.entity_type}</span>
          </div>
        ))}
      </div>
      <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
        <div className="mb-2 font-semibold">Pending &amp; Completed Executions</div>
        {(execsQ.data ?? []).map((ex) => (
          <div key={ex.id} className="flex items-center justify-between border-b py-2 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
            <span>{ex.entity_type} #{ex.entity_id} · Stage {ex.current_stage_order} ({ex.status})</span>
            {ex.status === "in_progress" && (
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={async () => {
                    await erpSend(accessToken, "POST", `/api/v1/workflows/executions/${ex.id}/decide`, { decision: "approved" });
                    await execsQ.refetch();
                  }}
                  className="rounded border px-2 py-1 text-[11px]"
                  style={inputStyle}
                >
                  Approve
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    await erpSend(accessToken, "POST", `/api/v1/workflows/executions/${ex.id}/decide`, { decision: "rejected" });
                    await execsQ.refetch();
                  }}
                  className="rounded border px-2 py-1 text-[11px]"
                  style={inputStyle}
                >
                  Reject
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
