import { authHeaders, parseApiResponse } from "@/services/auth-api";
import type {
  ActiveModulesResponse,
  AdminModuleDetail,
  BrandingResponse,
  IndustryRegistryItem,
  ModuleActionResponse,
  ModuleCatalogItem,
  ModuleConfigurationResponse,
  PlanTier,
  PreviewBrandingResponse,
  SwitchTenantResponse,
  TenantWithMembership,
  ThemeModePreference,
} from "@/types/branding";

export async function apiListMyTenants(token: string): Promise<TenantWithMembership[]> {
  const res = await fetch("/api/v1/tenants", {
    headers: { Accept: "application/json", ...authHeaders(token) },
    cache: "no-store",
  });
  return parseApiResponse<TenantWithMembership[]>(res);
}

export async function apiSwitchTenant(
  token: string,
  tenantId: string,
): Promise<SwitchTenantResponse> {
  const res = await fetch("/api/v1/tenants/switch", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify({ tenant_id: tenantId }),
  });
  return parseApiResponse<SwitchTenantResponse>(res);
}

export async function apiGetBranding(token: string): Promise<BrandingResponse> {
  const res = await fetch("/api/v1/branding", {
    headers: { Accept: "application/json", ...authHeaders(token) },
    cache: "no-store",
  });
  return parseApiResponse<BrandingResponse>(res);
}

export async function apiUpdateBranding(
  token: string,
  payload: {
    primary_color?: string;
    secondary_color?: string;
    accent_color?: string;
    theme_mode?: ThemeModePreference;
  },
): Promise<BrandingResponse> {
  const res = await fetch("/api/v1/branding", {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(payload),
  });
  return parseApiResponse<BrandingResponse>(res);
}

export async function apiPreviewBranding(
  token: string,
  payload: {
    primary_color: string;
    secondary_color?: string;
    accent_color?: string;
    theme_mode: ThemeModePreference;
  },
): Promise<PreviewBrandingResponse> {
  const res = await fetch("/api/v1/branding/preview", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(payload),
  });
  return parseApiResponse<PreviewBrandingResponse>(res);
}

export async function apiRegenerateBranding(token: string): Promise<BrandingResponse> {
  const res = await fetch("/api/v1/branding/regenerate", {
    method: "POST",
    headers: { Accept: "application/json", ...authHeaders(token) },
  });
  return parseApiResponse<BrandingResponse>(res);
}

export async function apiReplaceBrandingLogo(
  token: string,
  file: File,
): Promise<BrandingResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/v1/branding/logo", {
    method: "POST",
    headers: authHeaders(token),
    body: form,
  });
  return parseApiResponse<BrandingResponse>(res);
}

export async function apiListModules(token: string): Promise<ModuleCatalogItem[]> {
  const res = await fetch("/api/v1/modules", {
    headers: { Accept: "application/json", ...authHeaders(token) },
    cache: "no-store",
  });
  return parseApiResponse<ModuleCatalogItem[]>(res);
}

export async function apiGetActiveModules(token: string): Promise<ActiveModulesResponse> {
  const res = await fetch("/api/v1/modules/active", {
    headers: { Accept: "application/json", ...authHeaders(token) },
    cache: "no-store",
  });
  return parseApiResponse<ActiveModulesResponse>(res);
}

export async function apiActivateModule(
  token: string,
  moduleKey: string,
  reason?: string,
): Promise<ModuleActionResponse> {
  const res = await fetch(`/api/v1/modules/${encodeURIComponent(moduleKey)}/activate`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify({ reason }),
  });
  return parseApiResponse<ModuleActionResponse>(res);
}

export async function apiDeactivateModule(
  token: string,
  moduleKey: string,
  reason?: string,
): Promise<ModuleActionResponse> {
  const res = await fetch(`/api/v1/modules/${encodeURIComponent(moduleKey)}/deactivate`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify({ reason }),
  });
  return parseApiResponse<ModuleActionResponse>(res);
}

export async function apiGetModuleConfig(
  token: string,
  moduleKey: string,
): Promise<ModuleConfigurationResponse> {
  const res = await fetch(`/api/v1/modules/${encodeURIComponent(moduleKey)}/configuration`, {
    headers: { Accept: "application/json", ...authHeaders(token) },
    cache: "no-store",
  });
  return parseApiResponse<ModuleConfigurationResponse>(res);
}

export async function apiUpdateModuleConfig(
  token: string,
  moduleKey: string,
  configuration: Record<string, unknown>,
): Promise<ModuleConfigurationResponse> {
  const res = await fetch(`/api/v1/modules/${encodeURIComponent(moduleKey)}/configuration`, {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify({ configuration }),
  });
  return parseApiResponse<ModuleConfigurationResponse>(res);
}

// Super Admin APIs
export async function apiAdminListModules(token: string): Promise<AdminModuleDetail[]> {
  const res = await fetch("/api/v1/admin/modules", {
    headers: { Accept: "application/json", ...authHeaders(token) },
    cache: "no-store",
  });
  return parseApiResponse<AdminModuleDetail[]>(res);
}

export async function apiAdminCreateModule(
  token: string,
  payload: {
    module_key: string;
    module_name: string;
    description: string;
    category: string;
    version: string;
    is_core: boolean;
    is_active: boolean;
    min_plan_tier: PlanTier;
    route_path?: string;
    nav_group?: string;
    dependencies: Array<{ dependency_module_key: string; dependency_type: "required" | "recommended" }>;
  },
): Promise<AdminModuleDetail> {
  const res = await fetch("/api/v1/admin/modules", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(payload),
  });
  return parseApiResponse<AdminModuleDetail>(res);
}

export async function apiAdminUpdateModule(
  token: string,
  moduleId: string,
  payload: {
    module_name?: string;
    description?: string;
    category?: string;
    version?: string;
    is_active?: boolean;
    min_plan_tier?: PlanTier;
    dependencies?: Array<{ dependency_module_key: string; dependency_type: "required" | "recommended" }>;
  },
): Promise<AdminModuleDetail> {
  const res = await fetch(`/api/v1/admin/modules/${encodeURIComponent(moduleId)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(payload),
  });
  return parseApiResponse<AdminModuleDetail>(res);
}

export async function apiAdminListIndustries(token: string): Promise<IndustryRegistryItem[]> {
  const res = await fetch("/api/v1/admin/industries", {
    headers: { Accept: "application/json", ...authHeaders(token) },
    cache: "no-store",
  });
  return parseApiResponse<IndustryRegistryItem[]>(res);
}

export async function apiAdminCreateIndustry(
  token: string,
  payload: {
    industry_key: string;
    industry_name: string;
    description?: string;
    is_active: boolean;
    default_module_keys: string[];
  },
): Promise<IndustryRegistryItem> {
  const res = await fetch("/api/v1/admin/industries", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(payload),
  });
  return parseApiResponse<IndustryRegistryItem>(res);
}

export async function apiAdminUpdateIndustry(
  token: string,
  industryId: string,
  payload: {
    industry_name?: string;
    description?: string;
    is_active?: boolean;
    default_module_keys?: string[];
  },
): Promise<IndustryRegistryItem> {
  const res = await fetch(`/api/v1/admin/industries/${encodeURIComponent(industryId)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(payload),
  });
  return parseApiResponse<IndustryRegistryItem>(res);
}
