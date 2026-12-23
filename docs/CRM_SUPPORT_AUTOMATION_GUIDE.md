# Marketing, Support, SLA & Automation Guide

## Marketing & Email Consent
- Track campaigns (`crm_marketing_campaigns`), budgets, actual spend, lead/opportunity attribution, and ROI % using strict `Decimal` math.
- Email lists enforce explicit opt-in, suppression lists (`crm_email_suppressions`), unsubscribe tracking, and hourly rate caps (`crm_settings.email_hourly_rate_limit`).
- Outbound delivery goes through `EmailProviderAdapter`; when unconfigured, messages log as `provider_unconfigured` and `delivered_count` stays `0` (never fabricated).

## Customer Support, SLA & Knowledge Base
- SLA deadlines use `calculate_sla_deadline()` with `zoneinfo.ZoneInfo`, configurable business hours, and weekend exclusions (Nepal Saturday default).
- Scheduled Celery job `sweep_tenant_sla_breaches` detects breaches, marks tickets `escalated`, logs `crm_sla_events`, and notifies escalation targets.
- Customer Support Portal (`/support-portal`) strictly isolates tickets by `crm_customer_contacts.portal_user_id` and hides internal notes.
- Public KB endpoints serve strictly `status = 'published' AND visibility = 'public'`.

## Declarative Automation
- Rules (`crm_automation_rules`) allow only allowlisted triggers (`lead.created`, `opportunity.stage_changed`, `ticket.sla_breached`, etc.) and safe actions (`create_task`, `send_notification`, `log_reminder`).
- Zero arbitrary code execution (`eval`/`exec` prohibited). Idempotency keys prevent duplicate execution; `MAX_AUTOMATION_DEPTH = 2` prevents loops.
