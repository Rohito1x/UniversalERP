export interface RoadmapPhase {
  phase: number;
  title: string;
  summary: string;
  status: "complete" | "active" | "upcoming";
}

export const ROADMAP_PHASES: RoadmapPhase[] = [
  {
    phase: 0,
    title: "Discovery & Architecture",
    summary: "ADRs, ERD, DB schema design, API specification, security threat model, tenant isolation blueprint.",
    status: "complete",
  },
  {
    phase: 1,
    title: "Infrastructure & Foundation",
    summary: "Monorepo, FastAPI /api/v1/, PostgreSQL 17, SQLAlchemy 2.x, Psycopg 3, Alembic, Redis, Celery, Next.js shell, CI.",
    status: "complete",
  },
  {
    phase: 2,
    title: "Authentication & Multi-Tenancy",
    summary: "Argon2id auth, JWT/refresh rotation, MFA base, sessions, tenants, memberships, PostgreSQL RLS isolation tests.",
    status: "complete",
  },
  {
    phase: 3,
    title: "Business Onboarding & Verification",
    summary: "7-step onboarding, Nepal PAN/VAT, mandatory logo upload, dynamic legal document requirements, review workflow.",
    status: "active",
  },
  {
    phase: 4,
    title: "Dynamic Branding & Module Engine",
    summary: "Logo color extraction, accessible theme engine, industry & module registries, DAG dependency resolver.",
    status: "upcoming",
  },
  {
    phase: 5,
    title: "Core Business Management",
    summary: "CRM, products, warehouses, auditable stock movements, sales, purchases, quotations, orders, returns, branches.",
    status: "upcoming",
  },
  {
    phase: 6,
    title: "Invoicing & Financial Accounting",
    summary: "Concurrent-safe numbering, snapshots, A4/A5/thermal PDF, tax engine, balanced immutable double-entry ledger.",
    status: "upcoming",
  },
  {
    phase: 7,
    title: "Industry-Specific Modules",
    summary: "Retail, Restaurant, Education, Healthcare, Manufacturing, Construction, Hotel, Logistics, Agriculture, IT.",
    status: "upcoming",
  },
  {
    phase: 8,
    title: "HR, Payroll & Advanced Ops",
    summary: "Employees, attendance, leave, shifts, salary structures, payroll runs, payslips, approvals, recurring expenses.",
    status: "upcoming",
  },
  {
    phase: 9,
    title: "Super Admin & SaaS Subscriptions",
    summary: "Platform admin panel, verification queue, plans, limits, billing, usage metering, audited support access.",
    status: "upcoming",
  },
  {
    phase: 10,
    title: "Nepal Payment & Tax Integrations",
    summary: "eSewa, Khalti, Fonepay adapters, bank reconciliation, Nepal tax rules, authorized IRD/CBMS adapter shell.",
    status: "upcoming",
  },
  {
    phase: 11,
    title: "Android Application",
    summary: "Flutter/Dart mobile client with secure storage, workspace switching, offline sync & conflict handling.",
    status: "upcoming",
  },
  {
    phase: 12,
    title: "Security, Performance & QA",
    summary: "Full tenant isolation, IDOR/ASVS audit, concurrency & load testing, backup restore verification, E2E.",
    status: "upcoming",
  },
  {
    phase: 13,
    title: "Production Deployment",
    summary: "Hardened Linux/Docker/Nginx/HTTPS deployment, automated WAL backups, Prometheus/Grafana/Sentry, DR runbook.",
    status: "upcoming",
  },
];
