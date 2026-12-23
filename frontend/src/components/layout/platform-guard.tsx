"use client";

import { ArrowLeft, ShieldX } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { useAuth } from "@/lib/auth-provider";

const PUBLIC_OR_CONTROL_PREFIXES = [
  "/",
  "/auth",
  "/select-platform",
  "/onboarding",
  "/settings/branding",
  "/settings/modules",
  "/settings/platform",
  "/admin",
  "/super-admin",
  "/billing",
  "/support-portal",
  "/supplier-portal",
];

function matchesPrefix(pathname: string, prefix: string): boolean {
  if (prefix === "/") return pathname === "/";
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

export function PlatformGuard({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, platformContext, isLoading } = useAuth();

  if (isLoading || !user || !platformContext) {
    return <>{children}</>;
  }
  if (PUBLIC_OR_CONTROL_PREFIXES.some((p) => matchesPrefix(pathname, p))) {
    return <>{children}</>;
  }

  const isBlockedIndustry = platformContext.blocked_industry_routes.some((prefix) =>
    matchesPrefix(pathname, prefix),
  );

  if (isBlockedIndustry) {
    return (
      <div
        className="mx-auto my-12 max-w-xl space-y-5 rounded-2xl border p-8 text-center"
        style={{
          backgroundColor: "var(--tenant-surface)",
          borderColor: "var(--tenant-border)",
        }}
      >
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-red-100 text-red-600">
          <ShieldX className="h-7 w-7" />
        </div>
        <div className="space-y-2">
          <h2 className="text-xl font-bold">Access Denied — Platform Restricted</h2>
          <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
            Your active workspace <strong>{platformContext.tenant_name}</strong> is registered under{" "}
            <strong>{platformContext.platform.platform_name}</strong>. This route (
            <code>{pathname}</code>) belongs to a different industry platform and is also blocked
            server-side.
          </p>
        </div>
        <div className="flex flex-wrap justify-center gap-3">
          <Link
            href={platformContext.platform.dashboard_route || "/dashboard"}
            className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
          >
            <ArrowLeft className="h-4 w-4" /> Go to {platformContext.platform.platform_name}{" "}
            Dashboard
          </Link>
          <Link
            href="/settings/platform"
            className="rounded-lg border px-4 py-2 text-sm font-semibold"
            style={{ borderColor: "var(--tenant-border)" }}
          >
            Platform Settings
          </Link>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
