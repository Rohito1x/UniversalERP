# Phase 9 CRM API Documentation

## Authenticated CRM (`/api/v1/crm/*`)
- Dashboard & Sources: `GET /dashboard`, `GET /lead-sources`
- Leads & Forms: `GET/POST /leads`, `POST /leads/{id}/assign`, `POST /leads/{id}/convert`, `POST /scoring-rules`, `POST /lead-forms`
- Pipelines & Customer 360: `GET/POST /pipelines`, `GET/POST /opportunities`, `POST /opportunities/{id}/stage`, `POST /opportunities/{id}/quotation`, `GET /customers/{customer_id}/360`
- Activities & Comms: `GET/POST /activities`, `GET/POST /tasks`, `POST /tasks/{id}/comments`, `GET/POST /meetings`, `POST /communication-templates`, `GET /communications`
- Marketing: `GET/POST /campaigns`, `GET/POST /email-lists`, `POST /email-lists/subscribe`, `POST /email-lists/unsubscribe`, `POST /email-campaigns/send`
- Support, SLA, KB & Feedback: `POST /sla-policies`, `POST /sla/sweep`, `GET/POST /tickets`, `POST /tickets/{id}/reply`, `GET/POST /kb/articles`, `POST /kb/articles/{id}/publish`, `POST /feedback`
- Automation & Reports: `GET/POST /automation/rules`, `GET /reports/summary`, `GET /reports/leads-export`

## Public Endpoints (`/api/v1/crm-public/*`)
- `POST /{tenant_id}/forms/{slug}/submit` — Rate-limited (20 req/min/IP), honeypot spam check, fail-closed CAPTCHA hook, binds tenant RLS context explicitly; returns only `{status, reference}`.
- `GET /{tenant_id}/kb` — Rate-limited (60 req/min/IP); strictly filters `status = 'published' AND visibility = 'public'`.

## Customer Support Portal (`/api/v1/support-portal/*`)
- `GET/POST /tickets`, `GET /tickets/{id}/messages`, `POST /tickets/{id}/reply`, `GET /kb`
- Strictly binds customer access via `crm_customer_contacts.portal_user_id`; internal notes are always hidden and cross-customer access returns `403`.
