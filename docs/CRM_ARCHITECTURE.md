# CRM Architecture (Phase 9)

Phase 9 extends the existing modular monolith without duplicating core ERP tables:
- `backend/app/crm/engagement_models.py` — 43 tenant-owned tables covering Leads, Capture Forms, Scoring, Pipelines, Opportunities, Customer 360 extensions, Activities, Tasks, Meetings, Communications, Marketing Campaigns, Email Consent/Suppression, Support Tickets, SLA, Knowledge Base, Feedback, Automation & Audit.
- `backend/app/crm/adapters.py` — Provider adapter Protocols (Email, SMS, WhatsApp, Calendar, CAPTCHA). Unconfigured adapters return explicit `provider_unconfigured` / `False` — never fabricating delivery or CAPTCHA success.
- `backend/app/crm/engagement_service.py` — Dashboard, lead lifecycle, duplicate detection, scoring, assignment, pipelines, opportunities, Phase 5 quotation reuse (`create_quotation`), Customer 360, activities, tasks, meetings.
- `backend/app/crm/marketing_service.py` — Campaign ROI attribution, email lists, consent/unsubscribe/suppression enforcement, rate-capped campaign execution via adapter.
- `backend/app/crm/support_service.py` — Timezone-aware business-hours SLA math (Nepal Saturday weekend default, configurable), escalation notifications, support tickets, internal vs. customer-visible replies, customer portal isolation, draft/published KB workflow, CSAT feedback.
- `backend/app/crm/automation_service.py` — Safe declarative JSON trigger/condition/action allowlist (zero `eval`/`exec`), idempotency keys, loop depth cap (`MAX_AUTOMATION_DEPTH = 2`), append-only execution logs, CRM reports.
- `backend/app/workers/tasks/crm.py` — RLS-scoped Celery jobs (`sweep_tenant_sla_breaches`, `sweep_overdue_followups`).
