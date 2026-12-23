import { ApiRequestError } from "@/services/auth-api";
import type {
  PlatformAuditLog,
  PlatformChangeImpact,
  PlatformChangeRequest,
  PlatformContext,
  PlatformModuleMapping,
  PlatformSummary,
  SelectPlatformResponse,
  UserPlatformMembership,
} from "@/types/platform";

const API_BASE = "/api/v1";

async function req<T>(path: string, token: string | null, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
    cache: "no-store",
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const err = data?.error ?? data;
    throw new ApiRequestError(
      res.status,
      err?.code ?? "REQUEST_FAILED",
      err?.message ?? `Request failed (${res.status})`,
    );
  }
  return data as T;
}

export function apiListPublicPlatforms(): Promise<PlatformSummary[]> {
  return req<PlatformSummary[]>("/platforms", null);
}

export function apiListMyPlatforms(token: string): Promise<UserPlatformMembership[]> {
  return req<UserPlatformMembership[]>("/auth/my-platforms", token);
}

export function apiGetPlatformContext(token: string): Promise<PlatformContext> {
  return req<PlatformContext>("/auth/platform-context", token);
}

export function apiSelectPlatform(
  token: string,
  payload: { tenant_id: string; platform_id?: string; platform_code?: string },
): Promise<SelectPlatformResponse> {
  return req<SelectPlatformResponse>("/auth/select-platform", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function apiSwitchPlatform(
  token: string,
  payload: { tenant_id: string; platform_id?: string; platform_code?: string },
): Promise<SelectPlatformResponse> {
  return req<SelectPlatformResponse>("/auth/switch-platform", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function apiGetTenantAvailableModules(token: string): Promise<PlatformModuleMapping[]> {
  return req<PlatformModuleMapping[]>("/tenant/available-modules", token);
}

export function apiPreviewPlatformChangeImpact(
  token: string,
  targetPlatformId: string,
): Promise<PlatformChangeImpact> {
  return req<PlatformChangeImpact>(`/tenant/platform-change-impact/${targetPlatformId}`, token);
}

export function apiSubmitPlatformChangeRequest(
  token: string,
  payload: { target_platform_id: string; reason: string; owner_confirmed: boolean },
): Promise<PlatformChangeRequest> {
  return req<PlatformChangeRequest>("/tenant/platform-change-request", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function apiListTenantChangeRequests(token: string): Promise<PlatformChangeRequest[]> {
  return req<PlatformChangeRequest[]>("/tenant/platform-change-requests", token);
}

// --- Super Admin ---
export function apiAdminListPlatforms(token: string): Promise<PlatformSummary[]> {
  return req<PlatformSummary[]>("/admin/platforms", token);
}

export function apiAdminCreatePlatform(
  token: string,
  payload: Partial<PlatformSummary> & { platform_code: string; platform_name: string },
): Promise<PlatformSummary> {
  return req<PlatformSummary>("/admin/platforms", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function apiAdminUpdatePlatform(
  token: string,
  platformId: string,
  payload: Partial<PlatformSummary>,
): Promise<PlatformSummary> {
  return req<PlatformSummary>(`/admin/platforms/${platformId}`, token, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function apiAdminGetPlatformModules(
  token: string,
  platformId: string,
): Promise<PlatformModuleMapping[]> {
  return req<PlatformModuleMapping[]>(`/admin/platforms/${platformId}/modules`, token);
}

export function apiAdminUpdatePlatformModules(
  token: string,
  platformId: string,
  modules: Array<{
    module_id: string;
    is_enabled: boolean;
    is_shared: boolean;
    is_default: boolean;
    sort_order: number;
  }>,
): Promise<PlatformModuleMapping[]> {
  return req<PlatformModuleMapping[]>(`/admin/platforms/${platformId}/modules`, token, {
    method: "PUT",
    body: JSON.stringify({ modules }),
  });
}

export function apiAdminListChangeRequests(token: string): Promise<PlatformChangeRequest[]> {
  return req<PlatformChangeRequest[]>("/admin/platform-change-requests", token);
}

export function apiAdminReviewChangeRequest(
  token: string,
  requestId: string,
  payload: { decision: "approve" | "reject"; review_notes: string },
): Promise<PlatformChangeRequest> {
  return req<PlatformChangeRequest>(`/admin/platform-change-requests/${requestId}/review`, token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function apiAdminListPlatformAuditLogs(
  token: string,
  limit = 100,
): Promise<PlatformAuditLog[]> {
  return req<PlatformAuditLog[]>(`/admin/platform-audit-logs?limit=${limit}`, token);
}
