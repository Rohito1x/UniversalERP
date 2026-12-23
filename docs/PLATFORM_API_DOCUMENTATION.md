# Industry Platform API Documentation

## Public Discovery
- `GET /api/v1/platforms` — Lists all active industry platforms for onboarding and registration.

## Authentication & Platform Routing
- `GET /api/v1/auth/my-platforms` — Lists **only** the authenticated user's active, authorized tenant memberships and primary platforms.
- `GET /api/v1/auth/platform-context` — Returns authoritative active platform context (`allowed_module_keys`, `active_module_keys`, `allowed_routes`, `blocked_industry_routes`, `permissions`, `subscription_status`).
- `POST /api/v1/auth/select-platform` — Validates membership, primary platform match, user access status, and subscription status; rejects tampered `platform_id` / `platform_code` with `403 PLATFORM_MISMATCH`; binds `user_sessions.active_platform_id`; records audit log; returns fresh JWT.
- `POST /api/v1/auth/switch-platform` — Revalidates credentials/membership and switches active workspace/platform safely.

## Tenant Platform Management
- `GET /api/v1/tenant/platform` — Current workspace primary platform context.
- `GET /api/v1/tenant/available-modules` — Only modules allowed by the tenant's primary platform.
- `GET /api/v1/tenant/platform-change-impact/{target_platform_id}` — Preview preserved vs. incompatible modules without modifying data.
- `POST /api/v1/tenant/platform-change-request` — Owner/admin submits confirmed migration request.
- `GET /api/v1/tenant/platform-change-requests` — Migration history for the workspace.

## Super Admin Registry (`/api/v1/admin/*`, requires `is_platform_admin`)
- `GET /api/v1/admin/platforms` — All platforms (including disabled).
- `POST /api/v1/admin/platforms` — Create a new industry platform.
- `PUT /api/v1/admin/platforms/{platform_id}` — Update metadata, active status, route, or config.
- `GET /api/v1/admin/platforms/{platform_id}/modules` — Inspect module mappings.
- `PUT /api/v1/admin/platforms/{platform_id}/modules` — Bulk update module mappings (invalidates tenant caches).
- `GET /api/v1/admin/platform-change-requests` — Review queue.
- `POST /api/v1/admin/platform-change-requests/{request_id}/review` — Approve (`approve`) or reject (`reject`).
- `GET /api/v1/admin/platform-audit-logs` — Inspect append-only platform access & routing audit logs.

## Key Error Codes
- `403 PLATFORM_NOT_CONFIGURED` — Tenant has no active primary platform.
- `403 PLATFORM_DISABLED` — Platform globally disabled by super admin.
- `403 PLATFORM_ACCESS_DENIED` — User platform access missing, suspended, or revoked.
- `403 PLATFORM_MISMATCH` — Tampered/unauthorized `platform_id` or `platform_code`.
- `403 PLATFORM_MODULE_FORBIDDEN` — Requested module/route is not permitted for the tenant's primary platform.
- `402 SUBSCRIPTION_INACTIVE` — Tenant subscription is `cancelled`, `expired`, or `paused`.
