"use client";

import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Database,
  RefreshCw,
  Server,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import { ROADMAP_PHASES } from "@/lib/roadmap";
import {
  fetchPlatformMeta,
  fetchReadiness,
  fetchWorkerHealth,
} from "@/services/api-client";

type BadgeVariant = "ok" | "warn" | "error" | "neutral";

function StatusBadge({ label, variant }: { label: string; variant: BadgeVariant }) {
  const styles: Record<BadgeVariant, { bg: string; fg: string }> = {
    ok: { bg: "var(--status-ok-bg)", fg: "var(--status-ok)" },
    warn: { bg: "var(--status-warn-bg)", fg: "var(--status-warn)" },
    error: { bg: "var(--status-error-bg)", fg: "var(--status-error)" },
    neutral: { bg: "var(--tenant-surface-muted)", fg: "var(--tenant-text-muted)" },
  };
  return (
    <span
      className="inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold"
      style={{ backgroundColor: styles[variant].bg, color: styles[variant].fg }}
    >
      {label}
    </span>
  );
}

function StatusIcon({ healthy, isLoading }: { healthy: boolean | undefined; isLoading: boolean }) {
  if (isLoading) {
    return <RefreshCw className="h-5 w-5 animate-spin" style={{ color: "var(--tenant-text-muted)" }} />;
  }
  if (healthy === true) {
    return <CheckCircle2 className="h-5 w-5" style={{ color: "var(--status-ok)" }} />;
  }
  if (healthy === false) {
    return <XCircle className="h-5 w-5" style={{ color: "var(--status-error)" }} />;
  }
  return <AlertTriangle className="h-5 w-5" style={{ color: "var(--status-warn)" }} />;
}

export function SystemStatusPanel() {
  const readiness = useQuery({
    queryKey: ["system", "readiness"],
    queryFn: fetchReadiness,
  });
  const meta = useQuery({
    queryKey: ["system", "meta"],
    queryFn: fetchPlatformMeta,
  });
  const worker = useQuery({
    queryKey: ["system", "worker"],
    queryFn: fetchWorkerHealth,
  });

  const isRefreshing = readiness.isFetching || meta.isFetching || worker.isFetching;

  const refreshAll = () => {
    void readiness.refetch();
    void meta.refetch();
    void worker.refetch();
  };

  return (
    <div className="space-y-8">
      {/* Live Infrastructure Telemetry */}
      <section id="system-status" aria-labelledby="status-heading" className="space-y-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 id="status-heading" className="text-lg font-semibold tracking-tight">
              Live Infrastructure Telemetry
            </h2>
            <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
              Real-time status fetched directly from FastAPI <code>/api/v1/</code> probes. No simulated metrics.
            </p>
          </div>
          <button
            type="button"
            onClick={refreshAll}
            disabled={isRefreshing}
            className="inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition-opacity hover:opacity-90 disabled:opacity-60"
            style={{
              backgroundColor: "var(--tenant-primary)",
              color: "var(--tenant-primary-foreground)",
            }}
          >
            <RefreshCw className={isRefreshing ? "h-4 w-4 animate-spin" : "h-4 w-4"} />
            <span>{isRefreshing ? "Checking..." : "Run Health Check"}</span>
          </button>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {/* FastAPI */}
          <div
            className="rounded-xl border p-5"
            style={{
              backgroundColor: "var(--tenant-surface)",
              borderColor: "var(--tenant-border)",
            }}
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Server className="h-4 w-4" style={{ color: "var(--tenant-primary)" }} />
                <span className="text-sm font-medium">FastAPI Core</span>
              </div>
              <StatusIcon healthy={meta.isSuccess ? true : meta.isError ? false : undefined} isLoading={meta.isLoading} />
            </div>
            <p className="mt-3 text-xl font-semibold">
              {meta.isLoading
                ? "Checking..."
                : meta.isSuccess
                  ? `API ${meta.data.api_version}`
                  : "Unreachable"}
            </p>
            <p className="mt-1 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              {meta.isSuccess
                ? `v${meta.data.version} · ${meta.data.environment} · ${meta.data.default_country_code}/${meta.data.default_currency_code}`
                : meta.isError
                  ? "Backend API did not respond."
                  : "Awaiting response"}
            </p>
          </div>

          {/* PostgreSQL */}
          <div
            className="rounded-xl border p-5"
            style={{
              backgroundColor: "var(--tenant-surface)",
              borderColor: "var(--tenant-border)",
            }}
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Database className="h-4 w-4" style={{ color: "var(--tenant-primary)" }} />
                <span className="text-sm font-medium">PostgreSQL 17</span>
              </div>
              <StatusIcon
                healthy={readiness.data?.checks.database.healthy ?? (readiness.isError ? false : undefined)}
                isLoading={readiness.isLoading}
              />
            </div>
            <p className="mt-3 text-xl font-semibold">
              {readiness.isLoading
                ? "Checking..."
                : readiness.data?.checks.database.healthy
                  ? "Connected"
                  : "Unavailable"}
            </p>
            <p className="mt-1 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              {readiness.data?.checks.database.healthy
                ? `Rev ${readiness.data.checks.database.detail} · ${readiness.data.checks.database.latency_ms} ms`
                : readiness.data?.checks.database.error ?? "Database probe failed."}
            </p>
          </div>

          {/* Redis */}
          <div
            className="rounded-xl border p-5"
            style={{
              backgroundColor: "var(--tenant-surface)",
              borderColor: "var(--tenant-border)",
            }}
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4" style={{ color: "var(--tenant-primary)" }} />
                <span className="text-sm font-medium">Redis Broker</span>
              </div>
              <StatusIcon
                healthy={readiness.data?.checks.redis.healthy ?? (readiness.isError ? false : undefined)}
                isLoading={readiness.isLoading}
              />
            </div>
            <p className="mt-3 text-xl font-semibold">
              {readiness.isLoading
                ? "Checking..."
                : readiness.data?.checks.redis.healthy
                  ? "Connected"
                  : "Unavailable"}
            </p>
            <p className="mt-1 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              {readiness.data?.checks.redis.healthy
                ? `PING ${readiness.data.checks.redis.detail} · ${readiness.data.checks.redis.latency_ms} ms`
                : readiness.data?.checks.redis.error ?? "Redis probe failed."}
            </p>
          </div>

          {/* Celery Worker */}
          <div
            className="rounded-xl border p-5"
            style={{
              backgroundColor: "var(--tenant-surface)",
              borderColor: "var(--tenant-border)",
            }}
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Cpu className="h-4 w-4" style={{ color: "var(--tenant-primary)" }} />
                <span className="text-sm font-medium">Celery Worker</span>
              </div>
              <StatusIcon
                healthy={worker.data ? worker.data.status === "ok" : worker.isError ? false : undefined}
                isLoading={worker.isLoading}
              />
            </div>
            <p className="mt-3 text-xl font-semibold">
              {worker.isLoading
                ? "Checking..."
                : worker.data?.status === "ok"
                  ? `${worker.data.workers_responding} Online`
                  : "Offline"}
            </p>
            <p className="mt-1 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              {worker.data?.status === "ok"
                ? `Inspect ping · ${worker.data.latency_ms} ms`
                : worker.data?.error ?? "No active worker responded."}
            </p>
          </div>
        </div>
      </section>

      {/* Registered Backend Domain Map */}
      <section id="domain-map" aria-labelledby="domains-heading" className="space-y-4">
        <div>
          <h2 id="domains-heading" className="text-lg font-semibold tracking-tight">
            Modular Monolith Domain Packages
          </h2>
          <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
            Isolated packages returned from <code>GET /api/v1/meta</code> (domain logic lands sequentially from Phase 2 onward).
          </p>
        </div>

        <div
          className="rounded-xl border p-5"
          style={{
            backgroundColor: "var(--tenant-surface)",
            borderColor: "var(--tenant-border)",
          }}
        >
          {meta.isLoading ? (
            <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
              Loading domain registry from backend...
            </p>
          ) : meta.isSuccess ? (
            <div className="flex flex-wrap gap-2">
              {meta.data.planned_domains.map((domain) => (
                <span
                  key={domain}
                  className="rounded-md border px-2.5 py-1 font-mono text-xs"
                  style={{
                    backgroundColor: "var(--tenant-surface-muted)",
                    borderColor: "var(--tenant-border)",
                  }}
                >
                  app/{domain}
                </span>
              ))}
            </div>
          ) : (
            <p className="text-sm" style={{ color: "var(--status-error)" }}>
              Start the FastAPI backend to load the live domain list.
            </p>
          )}
        </div>
      </section>

      {/* Phased Delivery Roadmap */}
      <section id="phase-roadmap" aria-labelledby="roadmap-heading" className="space-y-4">
        <div>
          <h2 id="roadmap-heading" className="text-lg font-semibold tracking-tight">
            Phased Delivery Roadmap
          </h2>
          <p className="text-sm" style={{ color: "var(--tenant-text-muted)" }}>
            Strict acceptance-gated delivery plan from <code>docs/DEVELOPMENT_ROADMAP.md</code>.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {ROADMAP_PHASES.map((item) => {
            const badge: { label: string; variant: BadgeVariant } =
              item.status === "complete"
                ? { label: "Complete", variant: "ok" }
                : item.status === "active"
                  ? { label: "Phase 1 Foundation", variant: "warn" }
                  : { label: "Upcoming", variant: "neutral" };
            return (
              <div
                key={item.phase}
                className="flex flex-col justify-between rounded-xl border p-4"
                style={{
                  backgroundColor: "var(--tenant-surface)",
                  borderColor: "var(--tenant-border)",
                }}
              >
                <div className="flex items-start justify-between gap-3">
                  <h3 className="text-sm font-semibold">
                    Phase {item.phase} — {item.title}
                  </h3>
                  <StatusBadge label={badge.label} variant={badge.variant} />
                </div>
                <p className="mt-2 text-xs leading-relaxed" style={{ color: "var(--tenant-text-muted)" }}>
                  {item.summary}
                </p>
              </div>
            );
          })}
        </div>
      </section>

      {/* Security Baseline Summary */}
      <section id="security-baseline" aria-labelledby="security-heading" className="space-y-3">
        <h2 id="security-heading" className="text-lg font-semibold tracking-tight">
          Phase 1 Security Baseline Active
        </h2>
        <div
          className="grid grid-cols-1 gap-3 rounded-xl border p-5 text-sm sm:grid-cols-2 lg:grid-cols-3"
          style={{
            backgroundColor: "var(--tenant-surface)",
            borderColor: "var(--tenant-border)",
          }}
        >
          <div>
            <p className="font-semibold">Least-Privilege DB Role</p>
            <p className="mt-1 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              Runtime connects as <code>erp_app</code> (<code>NOSUPERUSER</code>, <code>NOBYPASSRLS</code>). Migrations run separately as <code>erp_migrator</code>.
            </p>
          </div>
          <div>
            <p className="font-semibold">Tenant-Safe Infrastructure Helpers</p>
            <p className="mt-1 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              Transaction-local <code>set_config(..., true)</code> helper and tenant-scoped Redis key builder prevent cross-tenant drift.
            </p>
          </div>
          <div>
            <p className="font-semibold">Hardened API &amp; Worker Defaults</p>
            <p className="mt-1 text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              Secret-redacted JSON logs, strict CORS allowlist, security headers, generic error envelopes, and JSON-only Celery serialization.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
