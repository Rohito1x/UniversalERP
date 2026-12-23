"use client";

import {
  Activity,
  Award,
  BadgeCheck,
  Banknote,
  BarChart3,
  Barcode,
  BedDouble,
  Bell,
  BookMarked,
  BookOpen,
  Boxes,
  Briefcase,
  Building2,
  Calendar,
  CalendarCheck,
  CalendarClock,
  CalendarRange,
  Car,
  ChefHat,
  ClipboardCheck,
  ClipboardList,
  ClipboardPen,
  Clock,
  Contact,
  CreditCard,
  Factory,
  FileCheck2,
  FileHeart,
  FileSignature,
  FileText,
  FlaskConical,
  Fuel,
  GitBranch,
  GraduationCap,
  Grid3x3,
  HardHat,
  HeartPulse,
  IdCard,
  Kanban,
  Layers,
  LayoutDashboard,
  Leaf,
  LifeBuoy,
  LogIn,
  LogOut,
  MapPin,
  Menu,
  Moon,
  Package,
  PackageCheck,
  Palette,
  Percent,
  Pill,
  Presentation,
  Puzzle,
  Receipt,
  ReceiptText,
  Route,
  ScanLine,
  Settings,
  ShieldAlert,
  ShoppingBag,
  ShoppingCart,
  Sparkles,
  Sprout,
  Stethoscope,
  Sun,
  Tags,
  TrendingUp,
  Truck,
  User,
  UserCheck,
  UserPlus,
  Users,
  UsersRound,
  UtensilsCrossed,
  Wallet,
  Wheat,
  Wrench,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useMemo, useState, type ComponentType, type ReactNode } from "react";

import { AuthBlobImage } from "@/components/auth/auth-blob-image";
import { PlatformGuard } from "@/components/layout/platform-guard";
import { useAuth } from "@/lib/auth-provider";
import { useBranding } from "@/lib/branding-provider";
import { useTheme } from "@/lib/theme-provider";
import { cn } from "@/lib/utils";
import type { NavigationItem } from "@/types/branding";

const ICON_MAP: Record<string, ComponentType<{ className?: string }>> = {
  Activity,
  Award,
  BadgeCheck,
  Banknote,
  BarChart3,
  Barcode,
  BedDouble,
  Bell,
  BookMarked,
  BookOpen,
  Boxes,
  Briefcase,
  Building2,
  Calendar,
  CalendarCheck,
  CalendarClock,
  CalendarRange,
  Car,
  ChefHat,
  ClipboardCheck,
  ClipboardList,
  ClipboardPen,
  Clock,
  Contact,
  CreditCard,
  Factory,
  FileCheck2,
  FileHeart,
  FileSignature,
  FileText,
  FlaskConical,
  Fuel,
  GitBranch,
  GraduationCap,
  Grid3x3,
  HardHat,
  HeartPulse,
  IdCard,
  Kanban,
  Layers,
  LayoutDashboard,
  Leaf,
  LifeBuoy,
  MapPin,
  Package,
  PackageCheck,
  Palette,
  Percent,
  Pill,
  Presentation,
  Puzzle,
  Receipt,
  ReceiptText,
  Route,
  ScanLine,
  Settings,
  ShoppingBag,
  ShoppingCart,
  Sparkles,
  Sprout,
  Stethoscope,
  Tags,
  TrendingUp,
  Truck,
  User,
  UserCheck,
  UserPlus,
  Users,
  UsersRound,
  UtensilsCrossed,
  Wallet,
  Wheat,
  Wrench,
};

function resolveIcon(name: string | null): ComponentType<{ className?: string }> {
  if (!name) return Puzzle;
  return ICON_MAP[name] ?? Puzzle;
}

export function AppShell({ children }: { children: ReactNode }) {
  const { mode, toggleMode } = useTheme();
  const { user, accessToken, activeTenantId, tenants, platforms, platformContext, logout, switchTenant } = useAuth();
  const { branding, activeModules } = useBranding();
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [switching, setSwitching] = useState(false);

  const activeTenants = useMemo(() => tenants.filter((t) => t.status === "active"), [tenants]);
  const currentTenant = activeTenants.find((t) => t.id === activeTenantId) ?? null;

  const groupedDynamicNav = useMemo(() => {
    const groups = new Map<string, NavigationItem[]>();
    for (const item of activeModules?.navigation ?? []) {
      const grp = item.nav_group || "Modules";
      if (!groups.has(grp)) groups.set(grp, []);
      groups.get(grp)!.push(item);
    }
    return Array.from(groups.entries());
  }, [activeModules]);

  const handleWorkspaceSwitch = async (nextTenantId: string) => {
    if (!nextTenantId || nextTenantId === activeTenantId) return;
    setSwitching(true);
    try {
      await switchTenant(nextTenantId);
    } finally {
      setSwitching(false);
    }
  };

  const navLinkClass = (href: string) =>
    cn(
      "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
      pathname === href ? "bg-white/15" : "hover:bg-white/10",
    );

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      {mobileOpen ? (
        <button
          type="button"
          aria-label="Close navigation menu"
          onClick={() => setMobileOpen(false)}
          className="fixed inset-0 z-30 bg-black/50 md:hidden"
        />
      ) : null}

      <aside
        aria-label="Primary Navigation"
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-64 flex-col transition-transform duration-200 md:static md:translate-x-0",
          mobileOpen ? "translate-x-0" : "-translate-x-full",
        )}
        style={{
          backgroundColor: "var(--tenant-sidebar)",
          color: "var(--tenant-sidebar-text)",
        }}
      >
        <div className="flex h-16 items-center justify-between border-b border-white/10 px-4">
          <div className="flex min-w-0 items-center gap-3">
            {accessToken && branding?.logo_url ? (
              <AuthBlobImage
                url={`${branding.logo_url}?v=${branding.version}&t=${activeTenantId ?? ""}`}
                accessToken={accessToken}
                alt={currentTenant ? `${currentTenant.tenant_name} logo` : "Business logo"}
                className="h-9 w-9 shrink-0 rounded-lg bg-white/95 object-contain p-0.5"
              />
            ) : (
              <div
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-sm font-bold tracking-tight"
                style={{
                  backgroundColor: "var(--brand-primary, var(--tenant-primary))",
                  color: "var(--brand-button-text, var(--tenant-primary-foreground))",
                }}
              >
                {currentTenant ? currentTenant.tenant_name.slice(0, 2).toUpperCase() : "UE"}
              </div>
            )}
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold leading-tight">
                {currentTenant ? currentTenant.tenant_name : "Universal ERP"}
              </p>
              <p
                className="truncate text-xs leading-tight"
                style={{ color: "var(--tenant-sidebar-muted)" }}
              >
                {platformContext
                  ? `${platformContext.platform.platform_name} · ${currentTenant?.membership_role ?? ""}`
                  : currentTenant
                    ? `${currentTenant.membership_role} · ${activeModules?.plan_tier ?? "free"}`
                    : "Dynamic Platform"}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label="Close sidebar"
            className="rounded-md p-1.5 hover:bg-white/10 md:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-4 overflow-y-auto p-3">
          {/* Dynamic module-registry driven navigation for the active workspace */}
          {activeTenantId && groupedDynamicNav.length > 0 ? (
            <>
              {groupedDynamicNav.map(([groupName, items]) => (
                <div key={groupName} className="space-y-1">
                  <p
                    className="px-3 text-[11px] font-semibold uppercase tracking-wider"
                    style={{ color: "var(--tenant-sidebar-muted)" }}
                  >
                    {groupName}
                  </p>
                  {items.map((item) => {
                    const Icon = resolveIcon(item.icon_name);
                    return (
                      <Link
                        key={item.module_key}
                        href={item.route_path}
                        onClick={() => setMobileOpen(false)}
                        className={navLinkClass(item.route_path)}
                        style={{ color: "var(--tenant-sidebar-text)" }}
                      >
                        <Icon className="h-4 w-4 shrink-0" />
                        <span className="truncate">{item.label}</span>
                      </Link>
                    );
                  })}
                </div>
              ))}
              <div className="space-y-1 border-t border-white/10 pt-3">
                <p
                  className="px-3 text-[11px] font-semibold uppercase tracking-wider"
                  style={{ color: "var(--tenant-sidebar-muted)" }}
                >
                  Workspace Control
                </p>
                <Link
                  href="/settings/branding"
                  onClick={() => setMobileOpen(false)}
                  className={navLinkClass("/settings/branding")}
                  style={{ color: "var(--tenant-sidebar-text)" }}
                >
                  <Palette className="h-4 w-4 shrink-0" />
                  <span>Branding &amp; Theme</span>
                </Link>
                <Link
                  href="/settings/modules"
                  onClick={() => setMobileOpen(false)}
                  className={navLinkClass("/settings/modules")}
                  style={{ color: "var(--tenant-sidebar-text)" }}
                >
                  <Puzzle className="h-4 w-4 shrink-0" />
                  <span>Module Manager</span>
                </Link>
                <Link
                  href="/settings/platform"
                  onClick={() => setMobileOpen(false)}
                  className={navLinkClass("/settings/platform")}
                  style={{ color: "var(--tenant-sidebar-text)" }}
                >
                  <Layers className="h-4 w-4 shrink-0" />
                  <span>Platform Settings</span>
                </Link>
                {platforms.length > 1 ? (
                  <Link
                    href="/select-platform"
                    onClick={() => setMobileOpen(false)}
                    className={navLinkClass("/select-platform")}
                    style={{ color: "var(--tenant-sidebar-text)" }}
                  >
                    <Building2 className="h-4 w-4 shrink-0" />
                    <span>Switch Platform</span>
                  </Link>
                ) : null}
              </div>
              <div className="space-y-1 border-t border-white/10 pt-3">
                <p
                  className="px-3 text-[11px] font-semibold uppercase tracking-wider"
                  style={{ color: "var(--tenant-sidebar-muted)" }}
                >
                  Enterprise Suites
                </p>
                <Link
                  href="/projects"
                  onClick={() => setMobileOpen(false)}
                  className={navLinkClass("/projects")}
                  style={{ color: "var(--tenant-sidebar-text)" }}
                >
                  <Kanban className="h-4 w-4 shrink-0" />
                  <span>Projects</span>
                </Link>
                <Link
                  href="/documents"
                  onClick={() => setMobileOpen(false)}
                  className={navLinkClass("/documents")}
                  style={{ color: "var(--tenant-sidebar-text)" }}
                >
                  <FileText className="h-4 w-4 shrink-0" />
                  <span>Documents (DMS)</span>
                </Link>
                <Link
                  href="/workflows"
                  onClick={() => setMobileOpen(false)}
                  className={navLinkClass("/workflows")}
                  style={{ color: "var(--tenant-sidebar-text)" }}
                >
                  <GitBranch className="h-4 w-4 shrink-0" />
                  <span>Workflows</span>
                </Link>
                <Link
                  href="/scm"
                  onClick={() => setMobileOpen(false)}
                  className={navLinkClass("/scm")}
                  style={{ color: "var(--tenant-sidebar-text)" }}
                >
                  <Truck className="h-4 w-4 shrink-0" />
                  <span>Supply Chain (SCM)</span>
                </Link>
                <Link
                  href="/bi"
                  onClick={() => setMobileOpen(false)}
                  className={navLinkClass("/bi")}
                  style={{ color: "var(--tenant-sidebar-text)" }}
                >
                  <BarChart3 className="h-4 w-4 shrink-0" />
                  <span>BI &amp; Analytics</span>
                </Link>
                <Link
                  href="/billing"
                  onClick={() => setMobileOpen(false)}
                  className={navLinkClass("/billing")}
                  style={{ color: "var(--tenant-sidebar-text)" }}
                >
                  <CreditCard className="h-4 w-4 shrink-0" />
                  <span>Subscription &amp; Billing</span>
                </Link>
              </div>
            </>
          ) : null}

          <div className="space-y-1 border-t border-white/10 pt-3">
            <p
              className="px-3 text-[11px] font-semibold uppercase tracking-wider"
              style={{ color: "var(--tenant-sidebar-muted)" }}
            >
              Platform
            </p>
            <Link
              href="/"
              onClick={() => setMobileOpen(false)}
              className={navLinkClass("/")}
              style={{ color: "var(--tenant-sidebar-text)" }}
            >
              <Activity className="h-4 w-4 shrink-0" />
              <span>System Status</span>
            </Link>
            <Link
              href="/auth"
              onClick={() => setMobileOpen(false)}
              className={navLinkClass("/auth")}
              style={{ color: "var(--tenant-sidebar-text)" }}
            >
              <LogIn className="h-4 w-4 shrink-0" />
              <span>Account / Sign In</span>
            </Link>
            <Link
              href="/onboarding"
              onClick={() => setMobileOpen(false)}
              className={navLinkClass("/onboarding")}
              style={{ color: "var(--tenant-sidebar-text)" }}
            >
              <Building2 className="h-4 w-4 shrink-0" />
              <span>Business Onboarding</span>
            </Link>
            <Link
              href="/onboarding/status"
              onClick={() => setMobileOpen(false)}
              className={navLinkClass("/onboarding/status")}
              style={{ color: "var(--tenant-sidebar-text)" }}
            >
              <ClipboardCheck className="h-4 w-4 shrink-0" />
              <span>Verification Status</span>
            </Link>
          </div>

          {user?.is_platform_admin ? (
            <div className="space-y-1 border-t border-white/10 pt-3">
              <p
                className="px-3 text-[11px] font-semibold uppercase tracking-wider"
                style={{ color: "var(--tenant-sidebar-muted)" }}
              >
                Super Admin
              </p>
              <Link
                href="/admin/onboarding"
                onClick={() => setMobileOpen(false)}
                className={navLinkClass("/admin/onboarding")}
                style={{ color: "var(--tenant-sidebar-text)" }}
              >
                <ShieldAlert className="h-4 w-4 shrink-0" />
                <span>Verification Queue</span>
              </Link>
              <Link
                href="/admin/modules"
                onClick={() => setMobileOpen(false)}
                className={navLinkClass("/admin/modules")}
                style={{ color: "var(--tenant-sidebar-text)" }}
              >
                <Settings className="h-4 w-4 shrink-0" />
                <span>Module Registry</span>
              </Link>
              <Link
                href="/admin/platforms"
                onClick={() => setMobileOpen(false)}
                className={navLinkClass("/admin/platforms")}
                style={{ color: "var(--tenant-sidebar-text)" }}
              >
                <Layers className="h-4 w-4 shrink-0" />
                <span>Platform Registry</span>
              </Link>
              <Link
                href="/super-admin"
                onClick={() => setMobileOpen(false)}
                className={navLinkClass("/super-admin")}
                style={{ color: "var(--tenant-sidebar-text)" }}
              >
                <Sparkles className="h-4 w-4 shrink-0" />
                <span>Control Center</span>
              </Link>
            </div>
          ) : null}
        </nav>

        <div
          className="border-t border-white/10 p-4 text-xs"
          style={{ color: "var(--tenant-sidebar-muted)" }}
        >
          {user ? (
            <div className="space-y-2">
              <p className="truncate font-semibold" style={{ color: "var(--tenant-sidebar-text)" }}>
                {user.full_name}
              </p>
              <p className="truncate">{user.email}</p>
              {user.is_platform_admin ? (
                <span className="inline-block rounded bg-amber-500/20 px-2 py-0.5 text-[11px] font-medium text-amber-200">
                  Platform Admin
                </span>
              ) : null}
              <button
                type="button"
                onClick={() => void logout()}
                className="mt-2 inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-white/15 px-3 py-1.5 text-xs font-medium hover:bg-white/10"
                style={{ color: "var(--tenant-sidebar-text)" }}
              >
                <LogOut className="h-3.5 w-3.5" />
                <span>Sign out</span>
              </button>
            </div>
          ) : (
            <p>Sign in to open your branded workspace or register a new business.</p>
          )}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header
          className="sticky top-0 z-20 flex h-16 items-center justify-between border-b px-4 sm:px-6"
          style={{
            backgroundColor: "var(--brand-header, var(--tenant-surface))",
            color: "var(--brand-header-text, var(--tenant-text))",
            borderColor: "var(--tenant-border)",
          }}
        >
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-md border p-2 md:hidden"
              style={{ borderColor: "var(--tenant-border)" }}
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="min-w-0">
              <h1 className="truncate text-sm font-semibold sm:text-base">
                {currentTenant ? currentTenant.tenant_name : "Universal ERP SaaS — Nepal First"}
              </h1>
              <p className="truncate text-xs" style={{ color: "var(--tenant-text-muted)" }}>
                {currentTenant
                  ? "Dynamic tenant branding & module-driven navigation"
                  : "Multi-tenant platform · onboarding, branding & module engine"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {activeTenants.length > 0 ? (
              <label className="hidden items-center gap-2 text-xs sm:inline-flex">
                <span className="sr-only">Switch workspace</span>
                <select
                  aria-label="Active business workspace"
                  disabled={switching}
                  value={activeTenantId ?? ""}
                  onChange={(e) => void handleWorkspaceSwitch(e.target.value)}
                  className="max-w-[200px] rounded-md border px-2.5 py-1.5 text-xs font-medium"
                  style={{
                    borderColor: "var(--tenant-border)",
                    backgroundColor: "var(--tenant-surface)",
                    color: "var(--tenant-text)",
                  }}
                >
                  {activeTenants.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.tenant_name}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}

            <a
              href="/api/docs"
              target="_blank"
              rel="noreferrer"
              className="hidden rounded-md border px-3 py-1.5 text-xs font-medium transition-opacity hover:opacity-85 lg:inline-flex"
              style={{ borderColor: "var(--tenant-border)" }}
            >
              OpenAPI
            </a>
            <button
              type="button"
              onClick={toggleMode}
              aria-label={`Switch to ${mode === "light" ? "dark" : "light"} mode`}
              className="inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition-colors"
              style={{
                borderColor: "var(--tenant-border)",
                backgroundColor: "var(--tenant-surface-muted)",
              }}
            >
              {mode === "light" ? (
                <>
                  <Moon className="h-3.5 w-3.5" />
                  <span>Dark</span>
                </>
              ) : (
                <>
                  <Sun className="h-3.5 w-3.5" />
                  <span>Light</span>
                </>
              )}
            </button>
          </div>
        </header>

        <main
          className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8"
          style={{ backgroundColor: "var(--brand-background, transparent)" }}
        >
          <PlatformGuard>{children}</PlatformGuard>
        </main>
      </div>
    </div>
  );
}
