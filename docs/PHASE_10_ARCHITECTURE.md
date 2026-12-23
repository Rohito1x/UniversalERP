# Phase 10 Architecture — Projects, DMS, Collaboration & Workflows

Phase 10 adds four modular monolith packages with zero table collisions against Phases 0–9:
- `backend/app/projects/` (`pm_*` prefix — avoids collision with Phase 7F Construction `project_*` and Phase 7J Consultancy `service_*`)
- `backend/app/dms/` (`dms_*` & `collab_*` — reuses Phase 3 `validate_and_sanitize_document()`, `get_object_storage()`, `build_document_storage_key()`, `assert_key_belongs_to_tenant()`)
- `backend/app/workflows/` (`wf_*` — declarative multi-stage approval engine across ERP entities, zero `eval`/`exec`)
- `backend/app/workers/tasks/projects.py` — RLS-scoped Celery job for idempotent recurring tasks

Reuses Phase 5 `next_document_number()` and `customers`/`expenses`, Phase 6 CSV exporter `export_rows_csv()`, and Phase 8 `departments`/`employees`/`in_app_notifications`.
