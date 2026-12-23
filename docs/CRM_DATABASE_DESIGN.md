# Phase 9 CRM Database Design (`0009_crm_pipeline_support`)

43 normalized tenant-owned tables added in migration `0009_crm_pipeline_support`:
- **9A Foundation & Leads:** `crm_settings`, `crm_lead_sources`, `crm_leads`, `crm_lead_capture_forms`, `crm_lead_form_submissions`, `crm_lead_assignments`, `crm_lead_scoring_rules`, `crm_lead_score_history`
- **9B Pipelines & Customer 360:** `crm_pipelines`, `crm_pipeline_stages`, `crm_opportunities`, `crm_opportunity_stage_history`, `crm_customer_contacts`, `crm_customer_segments`, `crm_customer_tags`, `crm_customer_tag_assignments`
- **9C Activities, Tasks, Meetings & Comms:** `crm_activities`, `crm_tasks`, `crm_task_comments`, `crm_meetings`, `crm_communication_templates`, `crm_communication_logs`
- **9D Marketing & Email:** `crm_marketing_campaigns`, `crm_campaign_contacts`, `crm_campaign_attributions`, `crm_email_lists`, `crm_email_subscriptions`, `crm_email_suppressions`, `crm_email_campaigns`
- **9E Support, SLA, KB & Feedback:** `crm_ticket_categories`, `crm_sla_policies`, `crm_escalation_rules`, `crm_support_tickets`, `crm_ticket_messages`, `crm_ticket_attachments`, `crm_sla_events`, `crm_knowledge_categories`, `crm_knowledge_articles`, `crm_knowledge_article_feedback`, `crm_customer_feedback`
- **9F Automation & Audit:** `crm_automation_rules`, `crm_automation_executions`, `crm_audit_logs`

Reused Phase 5/6/8 tables: `customers`, `customer_addresses`, `quotations`, `orders`, `customer_invoices`, `customer_payments`, `departments`, `employees`, `in_app_notifications`.

All 43 tables enforce `ENABLE + FORCE ROW LEVEL SECURITY` with `erp_app` grants. Append-only RLS (`UPDATE`/`DELETE` denied) protects `crm_audit_logs`, `crm_lead_score_history`, `crm_opportunity_stage_history`, and `crm_automation_executions`.
