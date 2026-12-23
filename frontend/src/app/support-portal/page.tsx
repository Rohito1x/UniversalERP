"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import { erpGet, erpSend } from "@/services/erp-api";

export default function SupportPortalPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [search, setSearch] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const enabled = Boolean(accessToken && activeTenantId);
  const ticketsQ = useQuery({
    queryKey: ["portal-tickets", activeTenantId],
    queryFn: () =>
      erpGet<Array<{ id: string; ticket_number: string; subject: string; status: string; priority: string }>>(
        accessToken!,
        "/api/v1/support-portal/tickets",
      ),
    enabled,
  });
  const kbQ = useQuery({
    queryKey: ["portal-kb", activeTenantId, search],
    queryFn: () =>
      erpGet<Array<{ title: string; slug: string; content: string }>>(
        accessToken!,
        `/api/v1/support-portal/kb${search ? `?search=${encodeURIComponent(search)}` : ""}`,
      ),
    enabled,
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Sign in to access the Customer Support Portal.</p>;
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
        <h1 className="text-2xl font-semibold">Customer Support Portal</h1>
        <p className="text-xs opacity-75">Submit and track strictly your own support tickets and browse published help articles.</p>
      </div>
      {msg && <div className="rounded border p-2 text-xs">{msg}</div>}
      <div className="grid gap-3 rounded-lg border p-4" style={cardStyle}>
        <input className={inputCls} style={inputStyle} placeholder="Ticket subject" value={subject} onChange={(e) => setSubject(e.target.value)} />
        <textarea className={inputCls} style={inputStyle} placeholder="Describe your issue..." value={description} onChange={(e) => setDescription(e.target.value)} />
        <button
          type="button"
          onClick={async () => {
            setMsg(null);
            try {
              await erpSend(accessToken, "POST", "/api/v1/support-portal/tickets", { subject, description, priority: "medium" });
              setSubject("");
              setDescription("");
              setMsg("Ticket submitted.");
              await ticketsQ.refetch();
            } catch (err) {
              setMsg(err instanceof ApiRequestError ? err.message : "Could not submit ticket.");
            }
          }}
          className="w-fit rounded bg-[var(--brand-primary,#2563eb)] px-3 py-2 text-xs text-white"
        >
          Submit Ticket
        </button>
      </div>
      <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
        <div className="mb-2 font-semibold">My Tickets</div>
        {(ticketsQ.data ?? []).map((t) => (
          <div key={t.id} className="flex justify-between border-b py-2 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
            <span><strong className="font-mono">{t.ticket_number}</strong> — {t.subject}</span>
            <span className="opacity-70">{t.priority} · {t.status}</span>
          </div>
        ))}
        {(ticketsQ.data ?? []).length === 0 && <p className="opacity-60">No tickets yet.</p>}
      </div>
      <div className="rounded-lg border p-4 text-xs" style={cardStyle}>
        <div className="mb-2 flex items-center justify-between gap-2">
          <span className="font-semibold">Knowledge Base</span>
          <input className={inputCls} style={inputStyle} placeholder="Search articles..." value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        {(kbQ.data ?? []).map((a) => (
          <div key={a.slug} className="border-b py-2 last:border-b-0" style={{ borderColor: "var(--tenant-border)" }}>
            <div className="font-medium">{a.title}</div>
            <div className="opacity-70">{a.content}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
