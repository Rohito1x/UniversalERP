export interface AuthUser {
  id: string;
  full_name: string;
  email: string;
  phone: string | null;
  email_verified: boolean;
  phone_verified: boolean;
  is_active: boolean;
  is_suspended: boolean;
  is_platform_admin: boolean;
  created_at: string;
  updated_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  active_tenant_id: string | null;
  user: AuthUser;
}

export interface Country {
  id: string;
  iso_code: string;
  name: string;
  currency_code: string;
  default_timezone: string;
  tax_schema: Record<string, unknown>;
}

export interface Province {
  id: string;
  country_id: string;
  code: string;
  name: string;
}

export interface District {
  id: string;
  province_id: string;
  name: string;
}

export interface Municipality {
  id: string;
  district_id: string;
  name: string;
  municipality_type: string;
}

export interface Industry {
  id: string;
  slug: string;
  name: string;
  description: string | null;
  default_modules: string[];
}

export interface ReferenceDataResponse {
  countries: Country[];
  provinces: Province[];
  districts: District[];
  municipalities: Municipality[];
  industries: Industry[];
  business_types: Array<{ code: string; label: string }>;
}

export interface LogoInfo {
  id: string;
  mime_type: string;
  file_size: number;
  width: number;
  height: number;
  sha256_hex: string;
  scan_status: string;
  uploaded_at: string;
  is_active: boolean;
  preview_url: string;
}

export interface DocumentRequirement {
  id: string;
  country_id: string;
  industry_id: string | null;
  business_type: string | null;
  document_type: string;
  display_name: string;
  is_required: boolean;
  validity_rules: Record<string, unknown>;
  is_active: boolean;
}

export interface BusinessDocument {
  id: string;
  document_type: string;
  document_number: string | null;
  issuing_authority: string | null;
  issue_date: string | null;
  expiry_date: string | null;
  original_filename: string;
  mime_type: string;
  file_size: number;
  scan_status: string;
  verification_status: string;
  rejection_reason: string | null;
  replaces_document_id: string | null;
  is_current: boolean;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
  download_url: string;
}

export interface VerificationHistoryItem {
  id: string;
  previous_status: string | null;
  new_status: string;
  action: string;
  comments: string | null;
  performed_by: string | null;
  created_at: string;
}

export interface BusinessProfile {
  id: string;
  legal_name: string;
  trading_name: string | null;
  registration_number: string | null;
  business_type: string;
  country_id: string;
  province_id: string | null;
  district_id: string | null;
  municipality_id: string | null;
  ward_number: string | null;
  street_address: string | null;
  postal_code: string | null;
  business_phone: string | null;
  business_email: string | null;
  website: string | null;
  establishment_date: string | null;
  employee_count: number | null;
  branch_count: number | null;
  industry_information: {
    primary_industry_id?: string | null;
    industry_ids?: string[];
    business_category?: string | null;
  };
}

export interface BusinessTaxProfile {
  id: string;
  country_id: string;
  tax_identifier_type: string | null;
  pan_number: string | null;
  vat_number: string | null;
  is_vat_registered: boolean;
  registration_status: string;
  tax_configuration: Record<string, unknown>;
}

export interface BusinessSettings {
  id: string;
  currency: string;
  timezone: string;
  fiscal_year: string | null;
  language: string;
  invoice_prefix: string;
  invoice_numbering_preferences: Record<string, unknown>;
  default_tax_configuration: Record<string, unknown>;
  default_payment_methods: string[];
  working_hours: Record<string, unknown>;
  branch_configuration: Record<string, unknown>;
}

export interface OnboardingApplication {
  id: string;
  tenant_id: string;
  tenant_status: string;
  owner_user_id: string;
  application_status: string;
  current_step: number;
  owner_information: {
    full_name?: string;
    email?: string;
    phone?: string | null;
    designation?: string | null;
    contact_address?: string | null;
  };
  business_profile: BusinessProfile | null;
  tax_profile: BusinessTaxProfile | null;
  settings: BusinessSettings | null;
  logo: LogoInfo | null;
  documents: BusinessDocument[];
  requirements: DocumentRequirement[];
  missing_items: string[];
  submitted_at: string | null;
  reviewed_at: string | null;
  approved_at: string | null;
  rejected_at: string | null;
  activated_at: string | null;
  rejection_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface OnboardingStatusResponse {
  application_id: string;
  tenant_id: string;
  tenant_status: string;
  application_status: string;
  submitted_at: string | null;
  approved_at: string | null;
  rejected_at: string | null;
  activated_at: string | null;
  rejection_reason: string | null;
  has_logo: boolean;
  missing_items: string[];
  documents: BusinessDocument[];
  verification_history: VerificationHistoryItem[];
  workspace_ready: boolean;
}

export interface AdminApplicationListItem {
  id: string;
  tenant_id: string;
  legal_name: string;
  business_type: string;
  country_iso: string | null;
  application_status: string;
  has_logo: boolean;
  submitted_at: string | null;
  created_at: string;
}

export interface AdminApplicationListResponse {
  items: AdminApplicationListItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface AdminApplicationDetail extends OnboardingApplication {
  internal_notes: string | null;
  verification_history: VerificationHistoryItem[];
}
