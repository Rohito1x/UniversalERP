export interface PlatformSummary {
  id: string;
  platform_code: string;
  platform_name: string;
  description: string;
  icon: string;
  industry_id: string | null;
  dashboard_route: string;
  theme_accent: string | null;
  is_active: boolean;
  sort_order: number;
  configuration: {
    short_label?: string;
    terminology?: { customer?: string };
    dashboard_widgets?: string[];
    supported_workflows?: string[];
    suite_routes?: string[];
    [key: string]: unknown;
  };
}

export interface UserPlatformMembership {
  tenant_id: string;
  tenant_name: string;
  tenant_slug: string;
  tenant_status: string;
  plan_tier: string;
  membership_role: string;
  access_status: string;
  platform: PlatformSummary;
  permissions: string[];
}

export interface PlatformContext {
  tenant_id: string;
  tenant_name: string;
  tenant_slug: string;
  tenant_status: string;
  plan_tier: string;
  membership_role: string;
  platform: PlatformSummary;
  allowed_module_keys: string[];
  active_module_keys: string[];
  allowed_routes: string[];
  blocked_industry_routes: string[];
  permissions: string[];
  subscription_status: string | null;
}

export interface SelectPlatformResponse {
  access_token: string;
  token_type: string;
  expires_in_seconds: number;
  context: PlatformContext;
}

export interface PlatformModuleMapping {
  module_id: string;
  module_key: string;
  module_name: string;
  category: string;
  is_enabled: boolean;
  is_shared: boolean;
  is_default: boolean;
  sort_order: number;
  tenant_status?: string | null;
  route_path?: string | null;
  min_plan_tier: string;
}

export interface PlatformChangeImpact {
  current_platform_code: string;
  target_platform_code: string;
  preserved_shared_modules: string[];
  incompatible_active_modules: string[];
  newly_available_modules: string[];
  data_preservation_note: string;
}

export interface PlatformChangeRequest {
  id: string;
  tenant_id: string;
  requested_by: string | null;
  current_platform_id: string;
  target_platform_id: string;
  current_platform_code: string | null;
  target_platform_code: string | null;
  status: string;
  reason: string;
  data_impact_summary: Partial<PlatformChangeImpact>;
  owner_confirmed: boolean;
  reviewed_by: string | null;
  review_notes: string | null;
  reviewed_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface PlatformAuditLog {
  id: string;
  user_id: string | null;
  tenant_id: string | null;
  previous_platform_id: string | null;
  selected_platform_id: string | null;
  action: string;
  outcome: string;
  reason: string | null;
  ip_address: string | null;
  device_info: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}
