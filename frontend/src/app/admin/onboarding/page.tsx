"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { AuthBlobImage } from "@/components/auth/auth-blob-image";
import { useAuth } from "@/lib/auth-provider";
import {
  adminDocAction,
  adminGetApplication,
  adminListApplications,
  adminPostAction,
  downloadAuthenticatedBlob,
  fetchReferenceData,
} from "@/services/onboarding-api";

export default function AdminOnboardingPage() {
  const { user, accessToken, isLoading: authLoading } = useAuth();
  const queryClient = useQueryClient();

  const [statusFilter, setStatusFilter] = useState("");
  const [countryFilter, setCountryFilter] = useState("");
  const [industryFilter, setIndustryFilter] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selectedAppId, setSelectedAppId] = useState<string | null>(null);
  const [reasonText, setReasonText] = useState("");
  const [noteText, setNoteText] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const refQuery = useQuery({
    queryKey: ["admin", "ref"],
    queryFn: () => fetchReferenceData(accessToken!),
    enabled: Boolean(accessToken && user?.is_platform_admin),
  });

  const listQuery = useQuery({
    queryKey: ["admin", "apps", statusFilter, countryFilter, industryFilter, search, page],
    queryFn: () =>
      adminListApplications(accessToken!, {
        status: statusFilter || undefined,
        country_id: countryFilter || undefined,
        industry_id: industryFilter || undefined,
        search: search || undefined,
        page,
        page_size: 15,
      }),
    enabled: Boolean(accessToken && user?.is_platform_admin),
  });

  const detailQuery = useQuery({
    queryKey: ["admin", "app-detail", selectedAppId],
    queryFn: () => adminGetApplication(accessToken!, selectedAppId!),
    enabled: Boolean(accessToken && user?.is_platform_admin && selectedAppId),
  });

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["admin", "apps"] });
    if (selectedAppId) {
      await queryClient.invalidateQueries({ queryKey: ["admin", "app-detail", selectedAppId] });
    }
  };

  const actionMutation = useMutation({
    mutationFn: ({ url, body }: { url: string; body?: Record<string, unknown> }) =>
      adminPostAction(accessToken!, url, body),
    onSuccess: async () => {
      setErrorMsg(null);
      setFeedback("Administrative action completed and audited.");
      setReasonText("");
      setNoteText("");
      await refresh();
    },
    onError: (err) => setErrorMsg(err instanceof Error ? err.message : "Action failed."),
  });

  const docMutation = useMutation({
    mutationFn: ({ id, action, reason }: { id: string; action: "approve" | "reject"; reason?: string }) =>
      adminDocAction(accessToken!, id, action, reason),
    onSuccess: async () => {
      setErrorMsg(null);
      setFeedback("Document verification updated.");
      await refresh();
    },
    onError: (err) => setErrorMsg(err instanceof Error ? err.message : "Document update failed."),
  });

  if (authLoading) {
    return <Loader2 className="h-5 w-5 animate-spin" />;
  }

  if (!user || !accessToken || !user.is_platform_admin) {
    return (
      <div className="mx-auto max-w-lg rounded-xl border p-6 text-center" style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}>
        <ShieldAlert className="mx-auto h-8 w-8" style={{ color: "var(--status-error)" }} />
        <h2 className="mt-2 text-lg font-semibold">Platform Administrator Access Required</h2>
        <p className="mt-1 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
          All verification review endpoints enforce backend <code>is_platform_admin</code> authorization and audit every access.
        </p>
        <Link href="/auth" className="mt-4 inline-flex rounded-lg px-4 py-2 text-xs font-semibold" style={{ backgroundColor: "var(--tenant-primary)", color: "var(--tenant-primary-foreground)" }}>
          Sign In
        </Link>
      </div>
    );
  }

  const detail = detailQuery.data;

  return (
    <div className="space-y-6">
      <div className="rounded-xl border p-5" style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}>
        <h2 className="text-lg font-semibold">Business Verification Queue</h2>
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Search legal/trading name..." className="rounded-lg border bg-transparent px-3 py-2 text-sm" />
          <select value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }} className="rounded-lg border bg-transparent px-3 py-2 text-sm">
            <option value="">All statuses</option>
            <option value="submitted">Submitted</option>
            <option value="under_review">Under Review</option>
            <option value="additional_information_required">Info Required</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="draft">Draft</option>
          </select>
          <select value={countryFilter} onChange={(e) => { setCountryFilter(e.target.value); setPage(1); }} className="rounded-lg border bg-transparent px-3 py-2 text-sm">
            <option value="">All countries</option>
            {refQuery.data?.countries.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          <select value={industryFilter} onChange={(e) => { setIndustryFilter(e.target.value); setPage(1); }} className="rounded-lg border bg-transparent px-3 py-2 text-sm">
            <option value="">All industries</option>
            {refQuery.data?.industries.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}
          </select>
        </div>
      </div>

      {errorMsg ? <div className="rounded-lg border p-3 text-xs" style={{ backgroundColor: "var(--status-error-bg)", color: "var(--status-error)" }}>{errorMsg}</div> : null}
      {feedback ? <div className="rounded-lg border p-3 text-xs" style={{ backgroundColor: "var(--status-ok-bg)", color: "var(--status-ok)" }}>{feedback}</div> : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Application List */}
        <div className="space-y-2 lg:col-span-5">
          {listQuery.data?.items.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setSelectedAppId(item.id)}
              className="flex w-full items-center justify-between rounded-xl border p-4 text-left text-xs transition-colors"
              style={{
                backgroundColor: "var(--tenant-surface)",
                borderColor: selectedAppId === item.id ? "var(--tenant-primary)" : "var(--tenant-border)",
              }}
            >
              <div>
                <p className="text-sm font-semibold">{item.legal_name}</p>
                <p style={{ color: "var(--tenant-text-muted)" }}>
                  {item.country_iso ?? "—"} · {item.business_type} · Logo: {item.has_logo ? "Yes" : "No"}
                </p>
              </div>
              <span className="font-semibold uppercase">{item.application_status.replaceAll("_", " ")}</span>
            </button>
          ))}
          <div className="flex items-center justify-between pt-2 text-xs">
            <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="rounded border px-3 py-1 disabled:opacity-40">Prev</button>
            <span>Page {page} · {listQuery.data?.total ?? 0} total</span>
            <button type="button" disabled={!listQuery.data || page * 15 >= listQuery.data.total} onClick={() => setPage((p) => p + 1)} className="rounded border px-3 py-1 disabled:opacity-40">Next</button>
          </div>
        </div>

        {/* Detail Inspector */}
        <div className="lg:col-span-7">
          {!selectedAppId ? (
            <div className="rounded-xl border p-6 text-sm" style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)", color: "var(--tenant-text-muted)" }}>
              Select an application to inspect logo, documents, tax profile, and history.
            </div>
          ) : detailQuery.isLoading || !detail ? (
            <div className="rounded-xl border p-6 text-sm" style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}>
              Loading application details...
            </div>
          ) : (
            <div className="space-y-4 rounded-xl border p-5" style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h3 className="text-lg font-semibold">{detail.business_profile?.legal_name}</h3>
                  <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
                    Status: <strong className="uppercase">{detail.application_status}</strong> · Tenant: <strong className="uppercase">{detail.tenant_status}</strong>
                  </p>
                </div>
                {detail.logo ? (
                  <AuthBlobImage url={detail.logo.preview_url} accessToken={accessToken} alt="Applicant logo" className="h-16 w-16 rounded-lg border object-contain" />
                ) : null}
              </div>

              <div className="space-y-2 text-xs">
                <p><strong>Owner:</strong> {detail.owner_information.full_name} ({detail.owner_information.email})</p>
                <p><strong>PAN / VAT:</strong> {detail.tax_profile?.pan_number || "—"} / {detail.tax_profile?.is_vat_registered ? detail.tax_profile.vat_number || "Pending" : "Not registered"}</p>
                <p><strong>Settings:</strong> {detail.settings?.currency} · {detail.settings?.timezone} · FY {detail.settings?.fiscal_year}</p>
              </div>

              <div className="space-y-2">
                <p className="text-xs font-semibold uppercase">Documents</p>
                {detail.documents.map((doc) => (
                  <div key={doc.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-2.5 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                    <div>
                      <p className="font-semibold">{doc.document_type} {!doc.is_current ? "(Historical)" : ""}</p>
                      <p style={{ color: "var(--tenant-text-muted)" }}>{doc.original_filename} · {doc.verification_status.toUpperCase()}</p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <button type="button" onClick={() => void downloadAuthenticatedBlob(accessToken, doc.download_url, doc.original_filename)} className="rounded border px-2 py-1">Download</button>
                      <button type="button" onClick={() => docMutation.mutate({ id: doc.id, action: "approve" })} className="rounded bg-emerald-700 px-2 py-1 text-white">Approve</button>
                      <button
                        type="button"
                        disabled={reasonText.trim().length < 5}
                        onClick={() => docMutation.mutate({ id: doc.id, action: "reject", reason: reasonText })}
                        className="rounded bg-red-700 px-2 py-1 text-white disabled:opacity-40"
                      >
                        Reject
                      </button>
                    </div>
                  </div>
                ))}
              </div>

              <div className="space-y-2 border-t pt-4" style={{ borderColor: "var(--tenant-border)" }}>
                <textarea
                  value={reasonText}
                  onChange={(e) => setReasonText(e.target.value)}
                  placeholder="Comments / rejection reason (required for reject or request-information, min 5 chars)"
                  className="w-full rounded-lg border bg-transparent px-3 py-2 text-xs"
                  rows={2}
                />
                <div className="flex flex-wrap gap-2">
                  <button type="button" onClick={() => actionMutation.mutate({ url: `/api/v1/admin/onboarding/applications/${detail.id}/start-review` })} className="rounded-lg border px-3 py-1.5 text-xs font-semibold">Start Review</button>
                  <button type="button" disabled={reasonText.trim().length < 5} onClick={() => actionMutation.mutate({ url: `/api/v1/admin/onboarding/applications/${detail.id}/request-information`, body: { comments: reasonText } })} className="rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40">Request Info</button>
                  <button type="button" onClick={() => actionMutation.mutate({ url: `/api/v1/admin/onboarding/applications/${detail.id}/approve`, body: { comments: reasonText || undefined } })} className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white">Approve &amp; Activate</button>
                  <button type="button" disabled={reasonText.trim().length < 5} onClick={() => actionMutation.mutate({ url: `/api/v1/admin/onboarding/applications/${detail.id}/reject`, body: { reason: reasonText } })} className="rounded-lg bg-red-700 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-40">Reject</button>
                </div>
              </div>

              <div className="space-y-2 border-t pt-4" style={{ borderColor: "var(--tenant-border)" }}>
                <p className="text-xs font-semibold uppercase">Internal Notes</p>
                <pre className="whitespace-pre-wrap rounded-lg border p-2 text-xs" style={{ borderColor: "var(--tenant-border)" }}>{detail.internal_notes || "No internal notes yet."}</pre>
                <div className="flex gap-2">
                  <input value={noteText} onChange={(e) => setNoteText(e.target.value)} placeholder="Add internal note..." className="flex-1 rounded-lg border bg-transparent px-3 py-1.5 text-xs" />
                  <button type="button" disabled={noteText.trim().length < 2} onClick={() => actionMutation.mutate({ url: `/api/v1/admin/onboarding/applications/${detail.id}/notes`, body: { note: noteText } })} className="rounded-lg border px-3 py-1.5 text-xs font-semibold">Add Note</button>
                </div>
              </div>

              <div className="space-y-1 border-t pt-4 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                <p className="font-semibold uppercase">Verification History</p>
                {detail.verification_history.map((h) => (
                  <p key={h.id}>
                    <strong>{h.action}</strong> ({h.previous_status ?? "none"} → {h.new_status}) {h.comments ? `— ${h.comments}` : ""}
                  </p>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
