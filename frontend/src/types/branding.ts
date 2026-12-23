export type ThemeModePreference = "light" | "dark" | "system";
export type ThemeSource = "auto" | "manual" | "default";
export type PlanTier = "free" | "starter" | "professional" | "enterprise" | "custom";

export interface TenantWithMembership {
  id: string;
  tenant_name: string;
  tenant_slug: string;
  status: string;
  membership_role: string;
  membership_status: string;
  joined_at: string | null;
}

export interface SwitchTenantResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  active_tenant: TenantWithMembership;
}

export interface ThemePalette {
  primary_color: string;
  primary_text_color: string;
  secondary_color: string;
  accent_color: string;
  background_color: string;
  surface_color: string;
  card_bg: string;
  sidebar_color: string;
  sidebar_text: string;
  sidebar_muted: string;
  header_color: string;
  header_text: string;
  text_color: string;
  muted_color: string;
  border_color: string;
  success_color: string;
  warning_color: string;
  error_color: string;
  button_bg: string;
  button_text: string;
  chart_colors: string[];
  contrast_checks: Record<string, number>;
}

export interface BrandingResponse {
  tenant_id: string;
  logo_id: string | null;
  logo_url: string | null;
  primary_color: string;
  secondary_color: string;
  accent_color: string;
  background_color: string;
  surface_color: string;
  sidebar_color: string;
  header_color: string;
  text_color: string;
  muted_color: string;
  border_color: string;
  light_theme: ThemePalette;
  dark_theme: ThemePalette;
  extracted_palette: {
    primary_color?: string;
    secondary_color?: string;
    accent_color?: string;
    dominant_swatches?: string[];
    fallback_used?: boolean;
    analyzed_pixels?: number;
    chromatic_pixels?: number;
  };
  css_variables_light: Record<string, string>;
  css_variables_dark: Record<string, string>;
  theme_mode: ThemeModePreference;
  theme_source: ThemeSource;
  version: number;
  updated_at: string;
}

export interface PreviewBrandingResponse {
  primary_color: string;
  secondary_color: string;
  accent_color: string;
  theme_mode: ThemeModePreference;
  light_theme: ThemePalette;
  dark_theme: ThemePalette;
  css_variables_light: Record<string, string>;
  css_variables_dark: Record<string, string>;
}

export interface ModuleDependencyInfo {
  module_key: string;
  module_name: string;
  dependency_type: "required" | "recommended";
  min_plan_tier: PlanTier;
  is_activated: boolean;
}

export interface ModuleCatalogItem {
  id: string;
  module_key: string;
  module_name: string;
  description: string;
  category: string;
  version: string;
  is_core: boolean;
  is_active: boolean;
  min_plan_tier: PlanTier;
  route_path: string | null;
  icon_name: string | null;
  nav_group: string | null;
  sort_order: number;
  required_permission: string | null;
  configuration_schema: Record<string, unknown>;
  dependencies: ModuleDependencyInfo[];
  dependents: string[];
  tenant_status: "active" | "inactive";
  activation_source: string | null;
  is_recommended_for_industry: boolean;
  is_plan_eligible: boolean;
  activated_at: string | null;
  deactivated_at: string | null;
}

export interface NavigationItem {
  module_key: string;
  label: string;
  route_path: string;
  icon_name: string | null;
  nav_group: string;
  sort_order: number;
  required_permission: string | null;
}

export interface ActiveModulesResponse {
  tenant_id: string;
  plan_tier: PlanTier;
  membership_role: string;
  permissions: string[];
  industries: Array<{
    id: string;
    industry_key: string;
    industry_name: string;
    is_primary: boolean;
  }>;
  modules: ModuleCatalogItem[];
  navigation: NavigationItem[];
  version: number;
}

export interface ModuleActionResponse {
  module: ModuleCatalogItem;
  auto_activated_dependencies: string[];
  affected_dependents: string[];
  message: string;
}

export interface ModuleConfigurationResponse {
  tenant_id: string;
  module_key: string;
  status: string;
  configuration: Record<string, unknown>;
  configuration_schema: Record<string, unknown>;
}

export interface IndustryRegistryItem {
  id: string;
  industry_key: string;
  industry_name: string;
  description: string | null;
  is_active: boolean;
  default_module_keys: string[];
  created_at: string;
  updated_at: string;
}

export interface AdminModuleDetail extends ModuleCatalogItem {
  active_tenant_count: number;
}
