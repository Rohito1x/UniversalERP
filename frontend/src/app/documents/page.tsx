"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpSend, erpUpload } from "@/services/erp-api";

export default function DocumentsPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [notice, setNotice] = useState<string | null>(null);
  const [convTitle, setConvTitle] = useState("");
  const [msgBody, setMsgBody] = useState("");
  const [selectedConv, setSelectedConv] = useState("");

  const enabled = Boolean(accessToken && activeTenantId);
  const docsQ = useQuery({
    queryKey: ["dms-docs", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; title: string; category: string; current_version: number; approval_status: string }>>(
        accessToken!,
        "/api/v1/dms/documents",
      ),
    enabled,
  });
  const convsQ = useQuery({
    queryKey: ["collab-convs", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; title: string; channel_type: string }>>(accessToken!, "/api/v1/collab/conversations"),
    enabled,
  });
  const activeConvId = selectedConv || convsQ.data?.[0]?.id || "";
  const msgsQ = useQuery({
    queryKey: ["collab-msgs", activeTenantId, activeConvId],
    queryFn: () =>
      erpGet<Array<{ id: string; body: string; created_at: string }>>(
        accessToken!,
        `/api/v1/collab/conversations/${activeConvId}/messages`,
      ),
    enabled: enabled && Boolean(activeConvId),
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to open Documents &amp; Collaboration.</p>;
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
        <h1 className="text-2xl font-semibold">Documents &amp; Team Collaboration</h1>
        <p className="text-xs opacity-75">Private S3 document versioning, approvals, SHA-256 e-signature requests &amp; discussions.</p>
      </div>
      {notice && <div className="rounded border px-3 py-2 text-xs">{notice}</div>}

      <div className="space-y-3 rounded-lg border p-4" style={cardStyle}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Central Document Repository</h2>
          <label className="cursor-pointer rounded bg-[var(--brand-primary,#2563eb)] px-3 py-1.5 text-xs text-white">
            Upload Document (PDF/PNG/JPEG)
            <input
              type="file"
              className="hidden"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                setNotice(null);
                try {
                  await erpUpload(accessToken, "/api/v1/dms/documents/upload", file);
                  setNotice("Document uploaded privately with SHA-256 checksum.");
                  await docsQ.refetch();
                } catch (err) {
                  setNotice(err instanceof ApiRequestError ? err.message : "Upload failed.");
                }
              }}
            />
          </label>
        </div>
        <div className="text-xs">
          {(docsQ.data ?? []).map((d) => (
            <div key={d.id} className="flex items-center justify-between border-b py-2 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
              <span>{d.title} (v{d.current_version})</span>
              <span className="opacity-70">{d.approval_status}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="space-y-3 rounded-lg border p-4" style={cardStyle}>
        <h2 className="text-sm font-semibold">Internal Team Discussions</h2>
        <div className="flex flex-wrap gap-2">
          <input className={inputCls} style={inputStyle} placeholder="New channel title" value={convTitle} onChange={(e) => setConvTitle(e.target.value)} />
          <button
            type="button"
            onClick={async () => {
              await erpSend(accessToken, "POST", "/api/v1/collab/conversations", { title: convTitle, channel_type: "project" });
              setConvTitle("");
              await convsQ.refetch();
            }}
            className="rounded border px-3 py-2 text-xs"
            style={inputStyle}
          >
            Create Channel
          </button>
        </div>
        {activeConvId && (
          <>
            <select className={inputCls} style={inputStyle} value={activeConvId} onChange={(e) => setSelectedConv(e.target.value)}>
              {(convsQ.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>{c.title}</option>
              ))}
            </select>
            <div className="space-y-1 text-xs">
              {(msgsQ.data ?? []).map((m) => (
                <div key={m.id} className="rounded border p-2" style={{ borderColor: "var(--tenant-border)" }}>
                  {m.body}
                </div>
              ))}
            </div>
            <div className="flex gap-2">
              <input className={`${inputCls} flex-1`} style={inputStyle} placeholder="Write a message..." value={msgBody} onChange={(e) => setMsgBody(e.target.value)} />
              <button
                type="button"
                onClick={async () => {
                  await erpSend(accessToken, "POST", `/api/v1/collab/conversations/${activeConvId}/messages`, { body: msgBody });
                  setMsgBody("");
                  await msgsQ.refetch();
                }}
                className="rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
              >
                Send
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
