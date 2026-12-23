"use client";

import { ArrowLeft, ArrowRight, CheckCircle2, Info } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect } from "react";

import { useBranding } from "@/lib/branding-provider";

const FALLBACK_ROUTE_MAP: Record<string, string> = {
  products: "/products",
  customers: "/customers",
  suppliers: "/suppliers",
  crm: "/crm",
  sales: "/sales",
  purchases: "/purchases",
  inventory: "/inventory",
  tax_config: "/tax",
  invoicing: "/invoices",
  expenses: "/expenses",
  accounting: "/accounting",
  reports: "/reports",
  employees: "/hr",
  payroll: "/payroll",
  farms: "/agriculture",
  crops: "/agriculture",
  harvests: "/agriculture",
  construction_projects: "/construction",
  sites: "/construction",
  equipment: "/construction",
  contractors: "/construction",
  project_expenses: "/construction",
  progress: "/construction",
  students: "/education",
  admissions: "/education",
  teachers: "/education",
  edu_attendance: "/education",
  timetable: "/education",
  examinations: "/education",
  results: "/education",
  school_fees: "/education",
  parent_portal: "/education",
  patients: "/healthcare",
  appointments: "/healthcare",
  doctors: "/healthcare",
  medical_records: "/healthcare",
  healthcare_billing: "/healthcare",
  pharmacy: "/healthcare",
  lab: "/healthcare",
  rooms: "/hotel",
  reservations: "/hotel",
  guests: "/hotel",
  housekeeping: "/hotel",
  hotel_billing: "/hotel",
  it_projects: "/consultancy",
  clients: "/consultancy",
  timesheets: "/consultancy",
  tickets: "/consultancy",
  contracts: "/consultancy",
  service_billing: "/consultancy",
  raw_materials: "/manufacturing",
  bom: "/manufacturing",
  production_plan: "/manufacturing",
  work_orders: "/manufacturing",
  qc: "/manufacturing",
  finished_goods: "/manufacturing",
  menu: "/restaurant",
  tables: "/restaurant",
  restaurant_orders: "/restaurant",
  kds: "/restaurant",
  recipes: "/restaurant",
  ingredients: "/restaurant",
  restaurant_billing: "/restaurant",
  pos: "/retail",
  barcode: "/retail",
  variants: "/retail",
  wholesale: "/retail",
  loyalty: "/retail",
  fleet: "/transport",
  vehicles: "/transport",
  drivers: "/transport",
  trips: "/transport",
  fuel: "/transport",
  maintenance: "/transport",
};

export default function ModulePlaceholderPage() {
  const params = useParams<{ moduleKey: string }>();
  const router = useRouter();
  const { activeModules } = useBranding();
  const normalizedSlug = (params?.moduleKey ?? "").replaceAll("-", "_");
  const mod =
    activeModules?.modules.find(
      (m) =>
        m.module_key === normalizedSlug ||
        m.route_path?.endsWith(`/${params?.moduleKey ?? ""}`),
    ) ?? null;

  const liveRoute =
    (mod?.route_path && !mod.route_path.startsWith("/modules/") ? mod.route_path : null) ??
    FALLBACK_ROUTE_MAP[normalizedSlug] ??
    null;

  useEffect(() => {
    if (liveRoute) {
      router.replace(liveRoute);
    }
  }, [liveRoute, router]);

  return (
    <div
      className="mx-auto max-w-2xl space-y-5 rounded-xl border p-6"
      style={{
        backgroundColor: "var(--brand-card, var(--tenant-surface))",
        borderColor: "var(--tenant-border)",
      }}
    >
      <Link
        href="/dashboard"
        className="inline-flex items-center gap-1.5 text-xs font-medium underline"
        style={{ color: "var(--brand-primary-text, var(--tenant-primary))" }}
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Dashboard
      </Link>

      <div>
        <div className="flex items-center gap-2">
          <h2 className="text-2xl font-bold">{mod ? mod.module_name : params?.moduleKey}</h2>
          {mod ? (
            <span
              className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium"
              style={{ backgroundColor: "var(--status-ok-bg)", color: "var(--status-ok)" }}
            >
              <CheckCircle2 className="h-3 w-3" /> Active
            </span>
          ) : null}
        </div>
        <p className="mt-1 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          {mod?.description ?? "Module metadata is managed through the Universal Module Registry."}
        </p>
      </div>

      {liveRoute ? (
        <div
          className="flex items-center justify-between gap-3 rounded-lg border p-4 text-sm"
          style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface-muted)" }}
        >
          <p>Redirecting to the live workspace for this module...</p>
          <Link
            href={liveRoute}
            className="inline-flex items-center gap-1 font-semibold underline"
            style={{ color: "var(--brand-primary-text, var(--tenant-primary))" }}
          >
            Open now <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      ) : (
        <div
          className="flex items-start gap-3 rounded-lg border p-4 text-sm"
          style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface-muted)" }}
        >
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
          <p>
            This module is active in the registry and its backend API services are live. A
            dedicated standalone UI page for this module key is not registered separately; manage
            notifications and events through your dashboard or API endpoints.
          </p>
        </div>
      )}

      {mod ? (
        <div className="grid gap-3 text-xs sm:grid-cols-2">
          <div className="rounded-lg border p-3" style={{ borderColor: "var(--tenant-border)" }}>
            <p style={{ color: "var(--tenant-text-muted)" }}>Module Key</p>
            <p className="mt-1 font-mono font-semibold">{mod.module_key}</p>
          </div>
          <div className="rounded-lg border p-3" style={{ borderColor: "var(--tenant-border)" }}>
            <p style={{ color: "var(--tenant-text-muted)" }}>Version &amp; Plan</p>
            <p className="mt-1 font-semibold capitalize">
              v{mod.version} · {mod.min_plan_tier}
            </p>
          </div>
        </div>
      ) : null}
    </div>
  );
}
