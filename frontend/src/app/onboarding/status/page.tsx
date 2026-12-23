"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Clock, Loader2, XCircle } from "lucide-react";
import Link from "next/link";

import { useAuth } from "@/lib/auth-provider";
import { fetchMyOnboardingStatus } from "@/services/onboarding-api";

export default function OnboardingStatusPage() {
  const { user, accessToken, isLoading: authLoading } = useAuth();
  const statusQuery = useQuery({
    queryKey: ["onboarding", "status"],
    queryFn: () => fetchMyOnboardingStatus(accessToken!),
    enabled: Boolean(accessToken),
  });

  if (authLoading || statusQuery.isLoading) {
    return (
      <div className="flex items-center gap-2 py-12 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
        <Loader2 className="h-4 w-4 animate-spin" />
        <span>Loading verification status...</span>
      </div>
    );
  }

  if (!user || !accessToken) {
    return (
      <div className="rounded-xl border p-6 text-sm" style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}>
        Please <Link href="/auth" className="underline">sign in</Link> to view your business verification status.
      </div>
    );
  }

  if (statusQuery.isError || !statusQuery.data) {
    return (
      <div className="rounded-xl border p-6 text-sm" style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}>
        No onboarding application found yet. <Link href="/onboarding" className="underline">Start business onboarding</Link>.
      </div>
    );
  }

  const data = statusQuery.data;
  const canResubmit = ["draft", "additional_information_required", "rejected"].includes(data.application_status);

  return (
    <div className="space-y-6">
      <div className="rounded-xl border p-6" style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold">Verification Status Dashboard</h2>
            <p className="mt-1 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              Application: <strong className="uppercase">{data.application_status.replaceAll("_", " ")}</strong> · Workspace Tenant:{" "}
              <strong className="uppercase">{data.tenant_status}</strong>
            </p>
          </div>
          {data.workspace_ready ? (
            <span className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold" style={{ backgroundColor: "var(--status-ok-bg)", color: "var(--status-ok)" }}>
              <CheckCircle2 className="h-4 w-4" /> Workspace Active
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold" style={{ backgroundColor: "var(--status-warn-bg)", color: "var(--status-warn)" }}>
              <Clock className="h-4 w-4" /> ERP Access Gated Until Approved
            </span>
          )}
        </div>

        {data.rejection_reason ? (
          <div className="mt-4 flex items-start gap-2 rounded-lg border p-3 text-xs" style={{ backgroundColor: "var(--status-error-bg)", color: "var(--status-error)" }}>
            <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-semibold">Rejection Reason</p>
              <p>{data.rejection_reason}</p>
            </div>
          </div>
        ) : null}

        {data.missing_items.length > 0 ? (
          <div className="mt-4 rounded-lg border p-3 text-xs" style={{ backgroundColor: "var(--status-warn-bg)", color: "var(--status-warn)" }}>
            <p className="font-semibold">Required Actions</p>
            <ul className="mt-1 list-disc pl-5">
              {data.missing_items.map((item) => <li key={item}>{item}</li>)}
            </ul>
          </div>
        ) : null}

        <div className="mt-5 flex flex-wrap gap-3">
          {canResubmit ? (
            <Link href="/onboarding" className="rounded-lg px-4 py-2 text-xs font-semibold" style={{ backgroundColor: "var(--tenant-primary)", color: "var(--tenant-primary-foreground)" }}>
              Update &amp; Resubmit Application
            </Link>
          ) : null}
          {data.workspace_ready ? (
            <Link href="/" className="rounded-lg px-4 py-2 text-xs font-semibold" style={{ backgroundColor: "var(--status-ok)", color: "#fff" }}>
              Open Platform Workspace
            </Link>
          ) : null}
        </div>
      </div>

      <div className="rounded-xl border p-6" style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}>
        <h3 className="text-base font-semibold">Document Verification</h3>
        <div className="mt-3 space-y-2">
          {data.documents.length === 0 ? (
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>No documents uploaded yet.</p>
          ) : (
            data.documents.map((doc) => (
              <div key={doc.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                <div>
                  <p className="font-semibold">{doc.document_type} {!doc.is_current ? "(Historical)" : ""}</p>
                  <p style={{ color: "var(--tenant-text-muted)" }}>{doc.original_filename}</p>
                  {doc.rejection_reason ? <p className="text-red-600">Reason: {doc.rejection_reason}</p> : null}
                </div>
                <span className="font-semibold uppercase">{doc.verification_status}</span>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="rounded-xl border p-6" style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}>
        <h3 className="text-base font-semibold">Verification Timeline</h3>
        <ol className="mt-3 space-y-2">
          {data.verification_history.map((h) => (
            <li key={h.id} className="rounded-lg border p-3 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
              <p className="font-semibold">
                {h.action} → <span className="uppercase">{h.new_status.replaceAll("_", " ")}</span>
              </p>
              {h.comments ? <p className="mt-1">{h.comments}</p> : null}
              <p className="mt-1" style={{ color: "var(--tenant-text-muted)" }}>{new Date(h.created_at).toLocaleString()}</p>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
