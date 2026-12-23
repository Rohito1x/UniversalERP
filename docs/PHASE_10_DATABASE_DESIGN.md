# Phase 10 Database Design (`0010_projects_dms_workflows`)

36 normalized tenant-owned tables created with `ENABLE + FORCE ROW LEVEL SECURITY` and `erp_app` grants:
- **Projects & Tasks (20):** `pm_project_statuses`, `pm_project_roles`, `pm_projects`, `pm_project_members`, `pm_project_milestones`, `pm_project_tasks`, `pm_task_checklists`, `pm_task_dependencies`, `pm_task_comments`, `pm_task_attachments`, `pm_time_entries`, `pm_timesheets`, `pm_timesheet_approvals`, `pm_resource_allocations`, `pm_budget_categories`, `pm_project_budgets`, `pm_project_cost_records`, `pm_recurring_task_rules`, `pm_activity_logs` (append-only), `pm_audit_logs` (append-only)
- **DMS, Signatures & Collaboration (11):** `dms_folders`, `dms_documents`, `dms_document_versions`, `dms_document_permissions`, `dms_document_access_logs` (append-only), `dms_document_approvals`, `dms_signature_requests`, `dms_signature_events` (append-only), `collab_conversations`, `collab_messages`, `collab_message_attachments`
- **Workflows (5):** `wf_definitions`, `wf_versions`, `wf_stages`, `wf_executions`, `wf_approval_records` (append-only)
