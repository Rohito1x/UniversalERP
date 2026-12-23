"use client";

import { ArrowRight, Building2, Lock, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useAuth } from "@/lib/auth-provider";

export default function SelectPlatformPage() {
  const router = useRouter();
  const { user, platforms, isLoading, selectPlatform } = useAuth();
  const [entering, setEntering] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (isLoading) return;
    if (!user) {
      router.replace("/auth");
      return;
    }
    if (platforms.length === 1 && platforms[0]) {
      const only = platforms[0];
      void (async () => {
        try {
          const res = await selectPlatform(only.tenant_id, only.platform.id);
          router.replace(res.context.platform.dashboard_route || "/dashboard");
        } catch (err) {
          setErrorMsg(err instanceof Error ? err.message : "Could not enter platform.");
        }
      })();
    }
  }, [isLoading, user, platforms, router, selectPlatform]);

  const handleEnter = async (tenantId: string, platformId: string) => {
    setErrorMsg(null);
    setEntering(tenantId);
    try {
      const res = await selectPlatform(tenantId, platformId);
      router.push(res.context.platform.dashboard_route || "/dashboard");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Platform selection denied.");
      setEntering(null);
    }
  };

  if (isLoading) {
    return (
      <div className="mx-auto max-w-2xl py-16 text-center text-sm text-slate-500">
        Loading your authorized industry platforms...
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6 py-6">
      <div className="space-y-2">
        <div className="inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700">
          <ShieldCheck className="h-3.5 w-3.5" /> Authorized Platform Routing
        </div>
        <h1 className="text-2xl font-bold tracking-tight">Select Your Business Platform</h1>
        <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          Showing only the industry ERP platforms verified for your active business memberships.
          Selections are validated server-side before issuing session context.
        </p>
      </div>

      {errorMsg ? (
        <div className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700">
          {errorMsg}
        </div>
      ) : null}

      {platforms.length === 0 ? (
        <div
          className="space-y-4 rounded-xl border p-8 text-center"
          style={{
            backgroundColor: "var(--tenant-surface)",
            borderColor: "var(--tenant-border)",
          }}
        >
          <Lock className="mx-auto h-10 w-10 text-slate-400" />
          <div className="space-y-1">
            <h2 className="text-lg font-semibold">No Active Industry Platform Assigned</h2>
            <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
              Complete business onboarding or ask your platform administrator to verify your
              workspace.
            </p>
          </div>
          <div className="flex flex-wrap justify-center gap-3">
            <Link
              href="/onboarding"
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
            >
              Start Onboarding
            </Link>
            {user?.is_platform_admin ? (
              <Link
                href="/super-admin"
                className="rounded-lg border px-4 py-2 text-sm font-semibold"
                style={{ borderColor: "var(--tenant-border)" }}
              >
                Open Super Admin Control Center
              </Link>
            ) : null}
          </div>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {platforms.map((item) => (
            <button
              key={`${item.tenant_id}:${item.platform.id}`}
              type="button"
              disabled={entering === item.tenant_id}
              onClick={() => void handleEnter(item.tenant_id, item.platform.id)}
              className="group flex flex-col justify-between gap-4 rounded-xl border p-5 text-left transition hover:shadow-md disabled:opacity-60"
              style={{
                backgroundColor: "var(--tenant-surface)",
                borderColor: "var(--tenant-border)",
              }}
            >
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span
                    className="inline-flex h-10 w-10 items-center justify-center rounded-lg text-white"
                    style={{ backgroundColor: item.platform.theme_accent || "#2563eb" }}
                  >
                    <Building2 className="h-5 w-5" />
                  </span>
                  <span className="rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize">
                    {item.membership_role} · {item.plan_tier}
                  </span>
                </div>
                <div>
                  <h2 className="text-lg font-semibold">{item.platform.platform_name}</h2>
                  <p className="text-sm font-medium" style={{ color: "var(--tenant-text-muted)" }}>
                    {item.tenant_name}
                  </p>
                </div>
                <p className="text-xs leading-relaxed" style={{ color: "var(--tenant-text-muted)" }}>
                  {item.platform.description}
                </p>
              </div>
              <div className="flex items-center justify-between border-t pt-3 text-xs font-semibold">
                <span className="text-blue-600">
                  {entering === item.tenant_id ? "Verifying access..." : "Enter Platform"}
                </span>
                <ArrowRight className="h-4 w-4 text-blue-600 transition-transform group-hover:translate-x-1" />
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
