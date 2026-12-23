# Phase 10 API Documentation

- **Projects (`/api/v1/projects/*`):** `GET /dashboard`, `GET/POST /`, `POST /{id}/members`, `GET/POST /{id}/tasks`, `POST /tasks/{id}/status`, `GET/POST /{id}/milestones`, `GET/POST /{id}/dependencies`, `POST /{id}/time/start`, `POST /time/{id}/stop`, `POST /time/manual`, `GET /time`, `POST /timesheets/submit`, `GET /timesheets`, `POST /timesheets/{id}/decide`, `POST /{id}/allocations`, `POST /{id}/costs`, `GET /{id}/budget`, `POST /recurring-rules`, `GET /{id}/activity`, `GET /reports/export-csv`
- **DMS (`/api/v1/dms/*`):** `POST /folders`, `GET /documents`, `POST /documents/upload`, `GET /documents/{id}/download`, `POST /documents/{id}/approve`, `POST /documents/{id}/signature-request`
- **Collaboration (`/api/v1/collab/*`):** `GET/POST /conversations`, `GET/POST /conversations/{id}/messages`
- **Workflows (`/api/v1/workflows/*`):** `GET/POST /definitions`, `GET/POST /executions`, `POST /executions/{id}/decide`

All endpoints enforce JWT authentication, active tenant RLS binding, and granular RBAC (`pm:*`, `dms:*`, `collab:*`, `wf:*`).
