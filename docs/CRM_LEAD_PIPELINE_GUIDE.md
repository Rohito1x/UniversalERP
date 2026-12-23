# Lead Management & Sales Pipeline Guide

## Lead Lifecycle
1. Capture leads manually via **CRM → Leads** or via embeddable public enquiry forms (`POST /api/v1/crm-public/{tenant_id}/forms/{slug}/submit`).
2. Duplicate detection normalizes Nepal (`+977`/10-digit) and international phone numbers plus lowercase emails, flagging `duplicate_of_lead_id` without silently merging records.
3. Configure tenant scoring rules (`POST /api/v1/crm/scoring-rules`) to compute declarative lead scores recorded in append-only `crm_lead_score_history`.
4. Assign leads manually or via round-robin (`auto_assign=true`); assignments trigger in-app notifications and automation rules.
5. Convert qualified leads (`POST /api/v1/crm/leads/{id}/convert`) directly into existing Phase 5 `customers` records and pipeline opportunities.

## Sales Pipeline
- Default pipelines provision 8 stages (New → Contacted → Qualified → Requirement Analysis → Proposal Sent → Negotiation → Won → Lost).
- Stage transitions append to immutable `crm_opportunity_stage_history`, recalculate `weighted_value = value * (probability / 100)` with `Decimal`, and attribute Won revenue to linked campaigns.
- Generate quotations directly from opportunities via Phase 5's existing `create_quotation()` service.
