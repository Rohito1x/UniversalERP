"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  FileUp,
  ImagePlus,
  Loader2,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { AuthBlobImage } from "@/components/auth/auth-blob-image";
import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import {
  createOnboardingApp,
  deleteMyDocument,
  deleteMyLogo,
  downloadAuthenticatedBlob,
  fetchMyOnboardingApp,
  fetchReferenceData,
  saveOnboardingDraft,
  submitOnboardingApp,
  uploadDocumentWithProgress,
  uploadLogoWithProgress,
} from "@/services/onboarding-api";

const STEPS = [
  "Owner Info",
  "Business Info",
  "Legal & Tax",
  "Business Logo",
  "Legal Docs",
  "Settings",
  "Review & Submit",
] as const;

export default function OnboardingPage() {
  const { user, accessToken, isLoading: authLoading } = useAuth();
  const router = useRouter();
  const queryClient = useQueryClient();

  const [step, setStep] = useState(1);
  const [message, setMessage] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [logoProgress, setLogoProgress] = useState<number>(0);
  const [docProgress, setDocProgress] = useState<number>(0);
  const [selectedLogoFile, setSelectedLogoFile] = useState<File | null>(null);
  const [cropX, setCropX] = useState<string>("");
  const [cropY, setCropY] = useState<string>("");
  const [cropW, setCropW] = useState<string>("");
  const [cropH, setCropH] = useState<string>("");

  // Start-onboarding welcome form state
  const [startLegalName, setStartLegalName] = useState("");
  const [startCountryId, setStartCountryId] = useState("");
  const [startBusinessType, setStartBusinessType] = useState("private_limited");
  const [startIndustryId, setStartIndustryId] = useState("");

  // Draft step states (synced when application loads)
  const [ownerForm, setOwnerForm] = useState({
    full_name: "",
    email: "",
    phone: "",
    designation: "Owner",
    contact_address: "",
  });
  const [bizForm, setBizForm] = useState({
    legal_name: "",
    trading_name: "",
    registration_number: "",
    business_type: "private_limited",
    country_id: "",
    province_id: "",
    district_id: "",
    municipality_id: "",
    ward_number: "",
    street_address: "",
    postal_code: "",
    business_phone: "",
    business_email: "",
    website: "",
    establishment_date: "",
    employee_count: "",
    branch_count: "1",
    primary_industry_id: "",
    industry_ids: [] as string[],
    business_category: "",
  });
  const [taxForm, setTaxForm] = useState({
    tax_identifier_type: "PAN",
    pan_number: "",
    vat_number: "",
    is_vat_registered: false,
    company_registration_number: "",
    firm_registration_details: "",
    registration_authority: "",
    registration_date: "",
    industry_license_details: "",
  });
  const [settingsForm, setSettingsForm] = useState({
    currency: "NPR",
    timezone: "Asia/Kathmandu",
    fiscal_year: "2083/84",
    language: "en",
    invoice_prefix: "INV",
    default_payment_methods: ["cash", "bank_transfer"],
    working_hours_text: "Sun-Fri 09:00-18:00",
    branch_name: "Head Office",
  });
  const [docMeta, setDocMeta] = useState({
    document_type: "business_registration_certificate",
    document_number: "",
    issuing_authority: "",
    issue_date: "",
    expiry_date: "",
  });
  const [selectedDocFile, setSelectedDocFile] = useState<File | null>(null);

  const refQuery = useQuery({
    queryKey: ["onboarding", "reference-data"],
    queryFn: () => fetchReferenceData(accessToken!),
    enabled: Boolean(accessToken),
  });

  const appQuery = useQuery({
    queryKey: ["onboarding", "application-me"],
    queryFn: async () => {
      try {
        return await fetchMyOnboardingApp(accessToken!);
      } catch (err) {
        if (err instanceof ApiRequestError && err.status === 404) return null;
        throw err;
      }
    },
    enabled: Boolean(accessToken),
  });

  const app = appQuery.data;

  // Populate default Nepal country on welcome form
  useEffect(() => {
    if (!refQuery.data || startCountryId) return;
    const nepal = refQuery.data.countries.find((c) => c.iso_code === "NP");
    setStartCountryId(nepal?.id ?? refQuery.data.countries[0]?.id ?? "");
    if (refQuery.data.industries[0]) {
      setStartIndustryId(refQuery.data.industries[0].id);
    }
  }, [refQuery.data, startCountryId]);

  // Hydrate editable draft forms whenever backend application loads
  useEffect(() => {
    if (!app) return;
    setStep(app.current_step || 1);
    setOwnerForm({
      full_name: app.owner_information.full_name ?? user?.full_name ?? "",
      email: app.owner_information.email ?? user?.email ?? "",
      phone: app.owner_information.phone ?? user?.phone ?? "",
      designation: app.owner_information.designation ?? "Owner",
      contact_address: app.owner_information.contact_address ?? "",
    });
    if (app.business_profile) {
      const bp = app.business_profile;
      setBizForm({
        legal_name: bp.legal_name,
        trading_name: bp.trading_name ?? "",
        registration_number: bp.registration_number ?? "",
        business_type: bp.business_type,
        country_id: bp.country_id,
        province_id: bp.province_id ?? "",
        district_id: bp.district_id ?? "",
        municipality_id: bp.municipality_id ?? "",
        ward_number: bp.ward_number ?? "",
        street_address: bp.street_address ?? "",
        postal_code: bp.postal_code ?? "",
        business_phone: bp.business_phone ?? "",
        business_email: bp.business_email ?? "",
        website: bp.website ?? "",
        establishment_date: bp.establishment_date ?? "",
        employee_count: bp.employee_count !== null ? String(bp.employee_count) : "",
        branch_count: bp.branch_count !== null ? String(bp.branch_count) : "1",
        primary_industry_id: bp.industry_information.primary_industry_id ?? "",
        industry_ids: bp.industry_information.industry_ids ?? [],
        business_category: bp.industry_information.business_category ?? "",
      });
    }
    if (app.tax_profile) {
      const tp = app.tax_profile;
      const cfg = tp.tax_configuration ?? {};
      setTaxForm({
        tax_identifier_type: tp.tax_identifier_type ?? "PAN",
        pan_number: tp.pan_number ?? "",
        vat_number: tp.vat_number ?? "",
        is_vat_registered: tp.is_vat_registered,
        company_registration_number: String(cfg.company_registration_number ?? ""),
        firm_registration_details: String(cfg.firm_registration_details ?? ""),
        registration_authority: String(cfg.registration_authority ?? ""),
        registration_date: String(cfg.registration_date ?? ""),
        industry_license_details: String(cfg.industry_license_details ?? ""),
      });
    }
    if (app.settings) {
      const s = app.settings;
      setSettingsForm({
        currency: s.currency,
        timezone: s.timezone,
        fiscal_year: s.fiscal_year ?? "",
        language: s.language,
        invoice_prefix: s.invoice_prefix,
        default_payment_methods: s.default_payment_methods ?? ["cash", "bank_transfer"],
        working_hours_text: String(
          (s.working_hours as { schedule?: string } | undefined)?.schedule ?? "Sun-Fri 09:00-18:00",
        ),
        branch_name: String(
          (s.branch_configuration as { head_office_name?: string } | undefined)?.head_office_name ??
            "Head Office",
        ),
      });
    }
  }, [app, user]);

  const provincesForCountry = useMemo(
    () => refQuery.data?.provinces.filter((p) => p.country_id === bizForm.country_id) ?? [],
    [refQuery.data, bizForm.country_id],
  );
  const districtsForProvince = useMemo(
    () => refQuery.data?.districts.filter((d) => d.province_id === bizForm.province_id) ?? [],
    [refQuery.data, bizForm.province_id],
  );
  const munisForDistrict = useMemo(
    () => refQuery.data?.municipalities.filter((m) => m.district_id === bizForm.district_id) ?? [],
    [refQuery.data, bizForm.district_id],
  );

  const createMutation = useMutation({
    mutationFn: () =>
      createOnboardingApp(accessToken!, {
        legal_name: startLegalName.trim(),
        country_id: startCountryId,
        business_type: startBusinessType,
        primary_industry_id: startIndustryId || null,
      }),
    onSuccess: (created) => {
      queryClient.setQueryData(["onboarding", "application-me"], created);
      setMessage("Onboarding draft created. Complete each step and save as you go.");
      setErrorMsg(null);
    },
    onError: (err) => setErrorMsg(err instanceof Error ? err.message : "Failed to start application."),
  });

  const saveDraftMutation = useMutation({
    mutationFn: (nextStep?: number) => {
      const payload: Record<string, unknown> = { current_step: nextStep ?? step };
      if (step === 1 || nextStep === undefined) {
        payload.owner_information = {
          full_name: ownerForm.full_name,
          email: ownerForm.email,
          phone: ownerForm.phone || null,
          designation: ownerForm.designation || null,
          contact_address: ownerForm.contact_address || null,
        };
      }
      if (step === 2 || nextStep === undefined) {
        payload.business_information = {
          legal_name: bizForm.legal_name,
          trading_name: bizForm.trading_name || null,
          registration_number: bizForm.registration_number || null,
          business_type: bizForm.business_type,
          country_id: bizForm.country_id,
          province_id: bizForm.province_id || null,
          district_id: bizForm.district_id || null,
          municipality_id: bizForm.municipality_id || null,
          ward_number: bizForm.ward_number || null,
          street_address: bizForm.street_address || null,
          postal_code: bizForm.postal_code || null,
          business_phone: bizForm.business_phone || null,
          business_email: bizForm.business_email || null,
          website: bizForm.website || null,
          establishment_date: bizForm.establishment_date || null,
          employee_count: bizForm.employee_count ? Number(bizForm.employee_count) : null,
          branch_count: bizForm.branch_count ? Number(bizForm.branch_count) : null,
          primary_industry_id: bizForm.primary_industry_id || null,
          industry_ids: bizForm.industry_ids,
          business_category: bizForm.business_category || null,
        };
      }
      if (step === 3 || nextStep === undefined) {
        payload.tax_information = {
          tax_identifier_type: taxForm.tax_identifier_type || null,
          pan_number: taxForm.pan_number || null,
          vat_number: taxForm.vat_number || null,
          is_vat_registered: taxForm.is_vat_registered,
          company_registration_number: taxForm.company_registration_number || null,
          firm_registration_details: taxForm.firm_registration_details || null,
          registration_authority: taxForm.registration_authority || null,
          registration_date: taxForm.registration_date || null,
          industry_license_details: taxForm.industry_license_details || null,
        };
      }
      if (step === 6 || nextStep === undefined) {
        payload.settings = {
          currency: settingsForm.currency,
          timezone: settingsForm.timezone,
          fiscal_year: settingsForm.fiscal_year || null,
          language: settingsForm.language,
          invoice_prefix: settingsForm.invoice_prefix,
          default_payment_methods: settingsForm.default_payment_methods,
          working_hours: { schedule: settingsForm.working_hours_text },
          branch_configuration: { head_office_name: settingsForm.branch_name },
        };
      }
      return saveOnboardingDraft(accessToken!, payload);
    },
    onSuccess: (updated, nextStep) => {
      queryClient.setQueryData(["onboarding", "application-me"], updated);
      setMessage("Draft saved.");
      setErrorMsg(null);
      if (typeof nextStep === "number") setStep(nextStep);
    },
    onError: (err) => setErrorMsg(err instanceof Error ? err.message : "Failed to save draft."),
  });

  const submitMutation = useMutation({
    mutationFn: () => submitOnboardingApp(accessToken!),
    onSuccess: (submitted) => {
      queryClient.setQueryData(["onboarding", "application-me"], submitted);
      setErrorMsg(null);
      setMessage("Application submitted for administrator verification.");
      router.push("/onboarding/status");
    },
    onError: (err) => {
      if (err instanceof ApiRequestError && err.details.length > 0) {
        setErrorMsg(`${err.message} ${err.details.map((d) => d.message).join(" ")}`);
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Submission failed.");
      }
    },
  });

  const handleUploadLogo = async () => {
    if (!selectedLogoFile || !accessToken) return;
    setErrorMsg(null);
    setMessage(null);
    setLogoProgress(0);
    const fd = new FormData();
    fd.append("file", selectedLogoFile);
    if (cropX && cropY && cropW && cropH) {
      fd.append("crop_x", cropX);
      fd.append("crop_y", cropY);
      fd.append("crop_width", cropW);
      fd.append("crop_height", cropH);
    }
    try {
      await uploadLogoWithProgress(accessToken, fd, setLogoProgress);
      setSelectedLogoFile(null);
      setMessage("Business logo validated, sanitized, and saved securely.");
      await queryClient.invalidateQueries({ queryKey: ["onboarding", "application-me"] });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Logo upload failed.");
    }
  };

  const handleUploadDoc = async () => {
    if (!selectedDocFile || !accessToken) return;
    setErrorMsg(null);
    setMessage(null);
    setDocProgress(0);
    const fd = new FormData();
    fd.append("document_type", docMeta.document_type);
    fd.append("file", selectedDocFile);
    if (docMeta.document_number) fd.append("document_number", docMeta.document_number);
    if (docMeta.issuing_authority) fd.append("issuing_authority", docMeta.issuing_authority);
    if (docMeta.issue_date) fd.append("issue_date", docMeta.issue_date);
    if (docMeta.expiry_date) fd.append("expiry_date", docMeta.expiry_date);
    try {
      await uploadDocumentWithProgress(accessToken, fd, setDocProgress);
      setSelectedDocFile(null);
      setMessage("Legal document uploaded to private storage.");
      await queryClient.invalidateQueries({ queryKey: ["onboarding", "application-me"] });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Document upload failed.");
    }
  };

  if (authLoading || appQuery.isLoading || refQuery.isLoading) {
    return (
      <div className="flex items-center gap-2 py-12 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
        <Loader2 className="h-4 w-4 animate-spin" />
        <span>Loading onboarding workspace...</span>
      </div>
    );
  }

  if (!user || !accessToken) {
    return (
      <div
        className="mx-auto max-w-xl rounded-xl border p-8 text-center"
        style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
      >
        <Building2 className="mx-auto h-10 w-10" style={{ color: "var(--tenant-primary)" }} />
        <h2 className="mt-3 text-xl font-semibold">Sign in to register your business</h2>
        <p className="mt-2 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          Every business onboarding application is strictly scoped to its authenticated owner account.
        </p>
        <Link
          href="/auth"
          className="mt-5 inline-flex rounded-lg px-5 py-2.5 text-sm font-semibold"
          style={{
            backgroundColor: "var(--tenant-primary)",
            color: "var(--tenant-primary-foreground)",
          }}
        >
          Go to Sign In / Register
        </Link>
      </div>
    );
  }

  // Welcome page (no draft started yet)
  if (!app) {
    return (
      <div className="mx-auto max-w-2xl space-y-6">
        <div
          className="rounded-xl border p-6 sm:p-8"
          style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
        >
          <h2 className="text-2xl font-semibold tracking-tight">Register Your Business</h2>
          <p className="mt-2 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
            Complete the 7-step onboarding wizard (Nepal-first defaults, extensible worldwide). A
            valid business logo and applicable legal documents are mandatory before activation.
          </p>

          {errorMsg ? (
            <div className="mt-4 rounded-lg border p-3 text-xs" style={{ backgroundColor: "var(--status-error-bg)", color: "var(--status-error)" }}>
              {errorMsg}
            </div>
          ) : null}

          <form
            className="mt-6 space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              createMutation.mutate();
            }}
          >
            <label className="block text-sm">
              <span className="font-medium">Legal business name</span>
              <input
                required
                value={startLegalName}
                onChange={(e) => setStartLegalName(e.target.value)}
                placeholder="e.g. Himalayan Traders Pvt. Ltd."
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
              />
            </label>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="block text-sm">
                <span className="font-medium">Country</span>
                <select
                  value={startCountryId}
                  onChange={(e) => setStartCountryId(e.target.value)}
                  className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                >
                  {refQuery.data?.countries.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} ({c.currency_code})
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-sm">
                <span className="font-medium">Business type</span>
                <select
                  value={startBusinessType}
                  onChange={(e) => setStartBusinessType(e.target.value)}
                  className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                >
                  {refQuery.data?.business_types.map((bt) => (
                    <option key={bt.code} value={bt.code}>
                      {bt.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="block text-sm">
              <span className="font-medium">Primary industry</span>
              <select
                value={startIndustryId}
                onChange={(e) => setStartIndustryId(e.target.value)}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
              >
                {refQuery.data?.industries.map((ind) => (
                  <option key={ind.id} value={ind.id}>
                    {ind.name}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="submit"
              disabled={createMutation.isPending || !startLegalName.trim() || !startCountryId}
              className="w-full rounded-lg py-2.5 text-sm font-semibold disabled:opacity-60"
              style={{
                backgroundColor: "var(--tenant-primary)",
                color: "var(--tenant-primary-foreground)",
              }}
            >
              {createMutation.isPending ? "Creating draft..." : "Start 7-Step Onboarding"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  const isLocked = !["draft", "additional_information_required", "rejected"].includes(
    app.application_status,
  );

  return (
    <div className="space-y-6">
      {/* Header & Progress Indicator */}
      <div
        className="rounded-xl border p-5"
        style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
      >
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-lg font-semibold">
              {app.business_profile?.legal_name ?? "Business Onboarding"}
            </h2>
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              Status: <strong className="uppercase">{app.application_status.replaceAll("_", " ")}</strong> · Tenant:{" "}
              <strong className="uppercase">{app.tenant_status}</strong>
            </p>
          </div>
          <Link
            href="/onboarding/status"
            className="inline-flex rounded-lg border px-3 py-1.5 text-xs font-semibold"
            style={{ borderColor: "var(--tenant-border)" }}
          >
            View Verification Status
          </Link>
        </div>

        <ol className="mt-5 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
          {STEPS.map((label, idx) => {
            const num = idx + 1;
            const active = step === num;
            return (
              <li key={label}>
                <button
                  type="button"
                  onClick={() => setStep(num)}
                  className="flex w-full items-center gap-2 rounded-lg border px-2.5 py-2 text-left text-xs font-medium"
                  style={
                    active
                      ? {
                          backgroundColor: "var(--tenant-primary)",
                          color: "var(--tenant-primary-foreground)",
                          borderColor: "var(--tenant-primary)",
                        }
                      : {
                          backgroundColor: "var(--tenant-surface-muted)",
                          borderColor: "var(--tenant-border)",
                        }
                  }
                >
                  <span className="font-bold">{num}.</span>
                  <span className="truncate">{label}</span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>

      {isLocked ? (
        <div
          className="rounded-xl border p-4 text-sm"
          style={{
            backgroundColor: "var(--status-warn-bg)",
            color: "var(--status-warn)",
            borderColor: "var(--status-warn)",
          }}
        >
          This application is <strong>{app.application_status.replaceAll("_", " ")}</strong> and
          locked from editing. Track progress on the Verification Status page.
        </div>
      ) : null}

      {errorMsg ? (
        <div
          role="alert"
          className="rounded-xl border p-3 text-xs font-medium"
          style={{
            backgroundColor: "var(--status-error-bg)",
            color: "var(--status-error)",
            borderColor: "var(--status-error)",
          }}
        >
          {errorMsg}
        </div>
      ) : null}
      {message ? (
        <div
          role="status"
          className="rounded-xl border p-3 text-xs font-medium"
          style={{
            backgroundColor: "var(--status-ok-bg)",
            color: "var(--status-ok)",
            borderColor: "var(--status-ok)",
          }}
        >
          {message}
        </div>
      ) : null}

      {/* Step Body */}
      <div
        className="rounded-xl border p-6"
        style={{ backgroundColor: "var(--tenant-surface)", borderColor: "var(--tenant-border)" }}
      >
        {step === 1 ? (
          <div className="space-y-4">
            <h3 className="text-base font-semibold">Step 1 — Owner Information</h3>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="text-sm">
                <span className="font-medium">Full name</span>
                <input
                  disabled={isLocked}
                  value={ownerForm.full_name}
                  onChange={(e) => setOwnerForm({ ...ownerForm, full_name: e.target.value })}
                  className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                />
              </label>
              <label className="text-sm">
                <span className="font-medium">Email</span>
                <input
                  disabled={isLocked}
                  type="email"
                  value={ownerForm.email}
                  onChange={(e) => setOwnerForm({ ...ownerForm, email: e.target.value })}
                  className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                />
              </label>
              <label className="text-sm">
                <span className="font-medium">Phone number</span>
                <input
                  disabled={isLocked}
                  value={ownerForm.phone}
                  onChange={(e) => setOwnerForm({ ...ownerForm, phone: e.target.value })}
                  className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                />
              </label>
              <label className="text-sm">
                <span className="font-medium">Designation</span>
                <input
                  disabled={isLocked}
                  value={ownerForm.designation}
                  onChange={(e) => setOwnerForm({ ...ownerForm, designation: e.target.value })}
                  className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                />
              </label>
              <label className="text-sm sm:col-span-2">
                <span className="font-medium">Contact address</span>
                <input
                  disabled={isLocked}
                  value={ownerForm.contact_address}
                  onChange={(e) => setOwnerForm({ ...ownerForm, contact_address: e.target.value })}
                  className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                />
              </label>
            </div>
          </div>
        ) : null}

        {step === 2 ? (
          <div className="space-y-4">
            <h3 className="text-base font-semibold">Step 2 — Business Information</h3>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <label className="text-sm">
                <span className="font-medium">Legal name</span>
                <input disabled={isLocked} value={bizForm.legal_name} onChange={(e) => setBizForm({ ...bizForm, legal_name: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Trading name</span>
                <input disabled={isLocked} value={bizForm.trading_name} onChange={(e) => setBizForm({ ...bizForm, trading_name: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Registration number</span>
                <input disabled={isLocked} value={bizForm.registration_number} onChange={(e) => setBizForm({ ...bizForm, registration_number: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Business type</span>
                <select disabled={isLocked} value={bizForm.business_type} onChange={(e) => setBizForm({ ...bizForm, business_type: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm">
                  {refQuery.data?.business_types.map((bt) => <option key={bt.code} value={bt.code}>{bt.label}</option>)}
                </select>
              </label>
              <label className="text-sm">
                <span className="font-medium">Country</span>
                <select disabled={isLocked} value={bizForm.country_id} onChange={(e) => setBizForm({ ...bizForm, country_id: e.target.value, province_id: "", district_id: "", municipality_id: "" })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm">
                  {refQuery.data?.countries.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </label>
              <label className="text-sm">
                <span className="font-medium">Province / State</span>
                <select disabled={isLocked} value={bizForm.province_id} onChange={(e) => setBizForm({ ...bizForm, province_id: e.target.value, district_id: "", municipality_id: "" })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm">
                  <option value="">Select province</option>
                  {provincesForCountry.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </label>
              <label className="text-sm">
                <span className="font-medium">District</span>
                <select disabled={isLocked} value={bizForm.district_id} onChange={(e) => setBizForm({ ...bizForm, district_id: e.target.value, municipality_id: "" })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm">
                  <option value="">Select district</option>
                  {districtsForProvince.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                </select>
              </label>
              <label className="text-sm">
                <span className="font-medium">Municipality / City</span>
                <select disabled={isLocked} value={bizForm.municipality_id} onChange={(e) => setBizForm({ ...bizForm, municipality_id: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm">
                  <option value="">Select municipality</option>
                  {munisForDistrict.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </select>
              </label>
              <label className="text-sm">
                <span className="font-medium">Ward number</span>
                <input disabled={isLocked} value={bizForm.ward_number} onChange={(e) => setBizForm({ ...bizForm, ward_number: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Street address</span>
                <input disabled={isLocked} value={bizForm.street_address} onChange={(e) => setBizForm({ ...bizForm, street_address: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Postal code</span>
                <input disabled={isLocked} value={bizForm.postal_code} onChange={(e) => setBizForm({ ...bizForm, postal_code: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Business phone</span>
                <input disabled={isLocked} value={bizForm.business_phone} onChange={(e) => setBizForm({ ...bizForm, business_phone: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Business email</span>
                <input disabled={isLocked} type="email" value={bizForm.business_email} onChange={(e) => setBizForm({ ...bizForm, business_email: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Website</span>
                <input disabled={isLocked} value={bizForm.website} onChange={(e) => setBizForm({ ...bizForm, website: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Establishment date</span>
                <input disabled={isLocked} type="date" value={bizForm.establishment_date} onChange={(e) => setBizForm({ ...bizForm, establishment_date: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Employees</span>
                <input disabled={isLocked} type="number" min={0} value={bizForm.employee_count} onChange={(e) => setBizForm({ ...bizForm, employee_count: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Branches</span>
                <input disabled={isLocked} type="number" min={1} value={bizForm.branch_count} onChange={(e) => setBizForm({ ...bizForm, branch_count: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Business category</span>
                <input disabled={isLocked} value={bizForm.business_category} onChange={(e) => setBizForm({ ...bizForm, business_category: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
            </div>
            <div className="space-y-2 pt-2">
              <span className="text-sm font-medium">Industries (select all that apply)</span>
              <div className="flex flex-wrap gap-2">
                {refQuery.data?.industries.map((ind) => {
                  const selected = bizForm.industry_ids.includes(ind.id) || bizForm.primary_industry_id === ind.id;
                  return (
                    <button
                      key={ind.id}
                      type="button"
                      disabled={isLocked}
                      onClick={() => {
                        const next = selected
                          ? bizForm.industry_ids.filter((id) => id !== ind.id)
                          : [...new Set([...bizForm.industry_ids, ind.id])];
                        setBizForm({
                          ...bizForm,
                          primary_industry_id: next[0] ?? "",
                          industry_ids: next,
                        });
                      }}
                      className="rounded-lg border px-3 py-1.5 text-xs font-medium"
                      style={
                        selected
                          ? {
                              backgroundColor: "var(--tenant-primary)",
                              color: "var(--tenant-primary-foreground)",
                              borderColor: "var(--tenant-primary)",
                            }
                          : { borderColor: "var(--tenant-border)" }
                      }
                    >
                      {ind.name}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        ) : null}

        {step === 3 ? (
          <div className="space-y-4">
            <h3 className="text-base font-semibold">Step 3 — Legal &amp; Tax Information</h3>
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              Fields adapt by country. VAT number is required only if VAT registration is enabled.
            </p>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="text-sm">
                <span className="font-medium">Tax ID type</span>
                <input disabled={isLocked} value={taxForm.tax_identifier_type} onChange={(e) => setTaxForm({ ...taxForm, tax_identifier_type: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">PAN / Primary Tax Number</span>
                <input disabled={isLocked} value={taxForm.pan_number} onChange={(e) => setTaxForm({ ...taxForm, pan_number: e.target.value })} placeholder="9 digits for Nepal PAN" className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="flex items-center gap-2 text-sm sm:col-span-2">
                <input disabled={isLocked} type="checkbox" checked={taxForm.is_vat_registered} onChange={(e) => setTaxForm({ ...taxForm, is_vat_registered: e.target.checked })} />
                <span>Business is VAT-registered</span>
              </label>
              {taxForm.is_vat_registered ? (
                <label className="text-sm">
                  <span className="font-medium">VAT Registration Number</span>
                  <input disabled={isLocked} value={taxForm.vat_number} onChange={(e) => setTaxForm({ ...taxForm, vat_number: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
                </label>
              ) : null}
              <label className="text-sm">
                <span className="font-medium">Company registration number</span>
                <input disabled={isLocked} value={taxForm.company_registration_number} onChange={(e) => setTaxForm({ ...taxForm, company_registration_number: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Registration authority</span>
                <input disabled={isLocked} value={taxForm.registration_authority} onChange={(e) => setTaxForm({ ...taxForm, registration_authority: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Registration date</span>
                <input disabled={isLocked} type="date" value={taxForm.registration_date} onChange={(e) => setTaxForm({ ...taxForm, registration_date: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm sm:col-span-2">
                <span className="font-medium">Firm / license details</span>
                <input disabled={isLocked} value={taxForm.industry_license_details} onChange={(e) => setTaxForm({ ...taxForm, industry_license_details: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
            </div>
          </div>
        ) : null}

        {step === 4 ? (
          <div className="space-y-4">
            <h3 className="text-base font-semibold">Step 4 — Mandatory Business Logo</h3>
            <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
              PNG or JPEG only (64×64 to 4096×4096 px, max 5 MB). Verified by magic bytes, malware
              scanned, EXIF-stripped, and stored privately. SVG is disabled.
            </p>
            {app.logo ? (
              <div className="flex flex-wrap items-center gap-4 rounded-lg border p-4" style={{ borderColor: "var(--tenant-border)" }}>
                <AuthBlobImage url={app.logo.preview_url} accessToken={accessToken} alt="Business logo preview" className="h-24 w-24 rounded-lg border object-contain" />
                <div className="space-y-1 text-xs">
                  <p className="font-semibold text-sm">Active Logo Uploaded</p>
                  <p>{app.logo.mime_type} · {app.logo.width}×{app.logo.height}px · {Math.round(app.logo.file_size / 1024)} KB</p>
                  {!isLocked ? (
                    <button
                      type="button"
                      onClick={async () => {
                        await deleteMyLogo(accessToken);
                        await queryClient.invalidateQueries({ queryKey: ["onboarding", "application-me"] });
                      }}
                      className="mt-2 inline-flex items-center gap-1 rounded border px-2.5 py-1 text-xs text-red-600"
                    >
                      <Trash2 className="h-3.5 w-3.5" /> Remove logo
                    </button>
                  ) : null}
                </div>
              </div>
            ) : null}

            {!isLocked ? (
              <div className="space-y-3 rounded-lg border border-dashed p-5" style={{ borderColor: "var(--tenant-border)" }}>
                <label className="flex cursor-pointer items-center gap-2 text-sm font-medium">
                  <ImagePlus className="h-5 w-5" style={{ color: "var(--tenant-primary)" }} />
                  <span>{selectedLogoFile ? selectedLogoFile.name : "Choose PNG or JPEG logo"}</span>
                  <input type="file" accept="image/png,image/jpeg" className="hidden" onChange={(e) => setSelectedLogoFile(e.target.files?.[0] ?? null)} />
                </label>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  <input placeholder="Crop X (opt)" value={cropX} onChange={(e) => setCropX(e.target.value)} className="rounded border bg-transparent px-2 py-1 text-xs" />
                  <input placeholder="Crop Y (opt)" value={cropY} onChange={(e) => setCropY(e.target.value)} className="rounded border bg-transparent px-2 py-1 text-xs" />
                  <input placeholder="Width (opt)" value={cropW} onChange={(e) => setCropW(e.target.value)} className="rounded border bg-transparent px-2 py-1 text-xs" />
                  <input placeholder="Height (opt)" value={cropH} onChange={(e) => setCropH(e.target.value)} className="rounded border bg-transparent px-2 py-1 text-xs" />
                </div>
                {logoProgress > 0 && logoProgress < 100 ? (
                  <div className="h-2 w-full overflow-hidden rounded bg-slate-200">
                    <div className="h-full transition-all" style={{ width: `${logoProgress}%`, backgroundColor: "var(--tenant-primary)" }} />
                  </div>
                ) : null}
                <button
                  type="button"
                  disabled={!selectedLogoFile}
                  onClick={() => void handleUploadLogo()}
                  className="rounded-lg px-4 py-2 text-xs font-semibold disabled:opacity-50"
                  style={{ backgroundColor: "var(--tenant-primary)", color: "var(--tenant-primary-foreground)" }}
                >
                  Upload &amp; Validate Logo
                </button>
              </div>
            ) : null}
          </div>
        ) : null}

        {step === 5 ? (
          <div className="space-y-5">
            <h3 className="text-base font-semibold">Step 5 — Legal Document Management</h3>
            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--tenant-text-muted)" }}>
                Dynamic Requirements Checklist
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {app.requirements.map((req) => {
                  const uploaded = app.documents.find((d) => d.is_current && d.document_type === req.document_type);
                  return (
                    <div key={req.id} className="flex items-center justify-between rounded-lg border p-3 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                      <div>
                        <p className="font-semibold">{req.display_name}</p>
                        <p style={{ color: "var(--tenant-text-muted)" }}>{req.is_required ? "Required" : "Conditional / Optional"}</p>
                      </div>
                      <span className="font-semibold uppercase">
                        {uploaded ? uploaded.verification_status : "Missing"}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>

            {!isLocked ? (
              <div className="space-y-3 rounded-lg border p-4" style={{ borderColor: "var(--tenant-border)" }}>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <select value={docMeta.document_type} onChange={(e) => setDocMeta({ ...docMeta, document_type: e.target.value })} className="rounded-lg border bg-transparent px-3 py-2 text-sm">
                    {app.requirements.map((r) => (
                      <option key={r.id} value={r.document_type}>{r.display_name}</option>
                    ))}
                    <option value="other_permit">Other Applicable Permit</option>
                  </select>
                  <input placeholder="Document number" value={docMeta.document_number} onChange={(e) => setDocMeta({ ...docMeta, document_number: e.target.value })} className="rounded-lg border bg-transparent px-3 py-2 text-sm" />
                  <input placeholder="Issuing authority" value={docMeta.issuing_authority} onChange={(e) => setDocMeta({ ...docMeta, issuing_authority: e.target.value })} className="rounded-lg border bg-transparent px-3 py-2 text-sm" />
                  <div className="grid grid-cols-2 gap-2">
                    <input type="date" value={docMeta.issue_date} onChange={(e) => setDocMeta({ ...docMeta, issue_date: e.target.value })} className="rounded-lg border bg-transparent px-2 py-2 text-xs" />
                    <input type="date" value={docMeta.expiry_date} onChange={(e) => setDocMeta({ ...docMeta, expiry_date: e.target.value })} className="rounded-lg border bg-transparent px-2 py-2 text-xs" />
                  </div>
                </div>
                <label className="flex cursor-pointer items-center gap-2 text-sm font-medium">
                  <FileUp className="h-4 w-4" style={{ color: "var(--tenant-primary)" }} />
                  <span>{selectedDocFile ? selectedDocFile.name : "Choose PDF, PNG, or JPEG (max 15 MB)"}</span>
                  <input type="file" accept="application/pdf,image/png,image/jpeg" className="hidden" onChange={(e) => setSelectedDocFile(e.target.files?.[0] ?? null)} />
                </label>
                {docProgress > 0 && docProgress < 100 ? (
                  <div className="h-2 w-full overflow-hidden rounded bg-slate-200">
                    <div className="h-full" style={{ width: `${docProgress}%`, backgroundColor: "var(--tenant-primary)" }} />
                  </div>
                ) : null}
                <button
                  type="button"
                  disabled={!selectedDocFile}
                  onClick={() => void handleUploadDoc()}
                  className="rounded-lg px-4 py-2 text-xs font-semibold disabled:opacity-50"
                  style={{ backgroundColor: "var(--tenant-primary)", color: "var(--tenant-primary-foreground)" }}
                >
                  Upload / Replace Document
                </button>
              </div>
            ) : null}

            <div className="space-y-2">
              {app.documents.map((doc) => (
                <div key={doc.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-xs" style={{ borderColor: "var(--tenant-border)" }}>
                  <div>
                    <p className="font-semibold">
                      {doc.document_type} {!doc.is_current ? "(Historical)" : ""}
                    </p>
                    <p style={{ color: "var(--tenant-text-muted)" }}>
                      {doc.original_filename} · {doc.verification_status.toUpperCase()}
                      {doc.rejection_reason ? ` · Reason: ${doc.rejection_reason}` : ""}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => void downloadAuthenticatedBlob(accessToken, doc.download_url, doc.original_filename)}
                      className="rounded border px-2.5 py-1"
                    >
                      Download
                    </button>
                    {!isLocked && doc.is_current ? (
                      <button
                        type="button"
                        onClick={async () => {
                          await deleteMyDocument(accessToken, doc.id);
                          await queryClient.invalidateQueries({ queryKey: ["onboarding", "application-me"] });
                        }}
                        className="rounded border px-2.5 py-1 text-red-600"
                      >
                        Remove
                      </button>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : null}

        {step === 6 ? (
          <div className="space-y-4">
            <h3 className="text-base font-semibold">Step 6 — Business Configuration</h3>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <label className="text-sm">
                <span className="font-medium">Currency</span>
                <input disabled={isLocked} value={settingsForm.currency} onChange={(e) => setSettingsForm({ ...settingsForm, currency: e.target.value.toUpperCase() })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Timezone</span>
                <input disabled={isLocked} value={settingsForm.timezone} onChange={(e) => setSettingsForm({ ...settingsForm, timezone: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Fiscal year</span>
                <input disabled={isLocked} value={settingsForm.fiscal_year} onChange={(e) => setSettingsForm({ ...settingsForm, fiscal_year: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Invoice prefix</span>
                <input disabled={isLocked} value={settingsForm.invoice_prefix} onChange={(e) => setSettingsForm({ ...settingsForm, invoice_prefix: e.target.value.toUpperCase() })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm">
                <span className="font-medium">Preferred language</span>
                <select disabled={isLocked} value={settingsForm.language} onChange={(e) => setSettingsForm({ ...settingsForm, language: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm">
                  <option value="en">English</option>
                  <option value="ne">Nepali (ne)</option>
                </select>
              </label>
              <label className="text-sm">
                <span className="font-medium">Head office branch</span>
                <input disabled={isLocked} value={settingsForm.branch_name} onChange={(e) => setSettingsForm({ ...settingsForm, branch_name: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
              <label className="text-sm sm:col-span-2">
                <span className="font-medium">Working hours</span>
                <input disabled={isLocked} value={settingsForm.working_hours_text} onChange={(e) => setSettingsForm({ ...settingsForm, working_hours_text: e.target.value })} className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm" />
              </label>
            </div>
          </div>
        ) : null}

        {step === 7 ? (
          <div className="space-y-4">
            <h3 className="text-base font-semibold">Step 7 — Application Review &amp; Submit</h3>
            {app.missing_items.length > 0 ? (
              <div className="rounded-lg border p-4 text-xs" style={{ backgroundColor: "var(--status-warn-bg)", color: "var(--status-warn)" }}>
                <p className="flex items-center gap-1.5 font-semibold">
                  <AlertTriangle className="h-4 w-4" /> Complete these items before submitting:
                </p>
                <ul className="mt-2 list-disc space-y-1 pl-5">
                  {app.missing_items.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            ) : (
              <div className="flex items-center gap-2 rounded-lg border p-4 text-xs font-medium" style={{ backgroundColor: "var(--status-ok-bg)", color: "var(--status-ok)" }}>
                <CheckCircle2 className="h-4 w-4" /> All mandatory requirements are satisfied and ready for submission.
              </div>
            )}

            <div className="grid grid-cols-1 gap-4 text-xs sm:grid-cols-2">
              <div className="rounded-lg border p-3" style={{ borderColor: "var(--tenant-border)" }}>
                <p className="font-semibold">Owner</p>
                <p className="mt-1">{app.owner_information.full_name} · {app.owner_information.email}</p>
              </div>
              <div className="rounded-lg border p-3" style={{ borderColor: "var(--tenant-border)" }}>
                <p className="font-semibold">Business</p>
                <p className="mt-1">{app.business_profile?.legal_name} ({app.business_profile?.business_type})</p>
              </div>
              <div className="rounded-lg border p-3" style={{ borderColor: "var(--tenant-border)" }}>
                <p className="font-semibold">Tax &amp; Settings</p>
                <p className="mt-1">PAN: {app.tax_profile?.pan_number || "—"} · VAT: {app.tax_profile?.is_vat_registered ? app.tax_profile.vat_number || "Pending" : "Not registered"} · {app.settings?.currency} / FY {app.settings?.fiscal_year}</p>
              </div>
              <div className="rounded-lg border p-3" style={{ borderColor: "var(--tenant-border)" }}>
                <p className="font-semibold">Logo &amp; Documents</p>
                <p className="mt-1">Logo: {app.logo ? "Uploaded" : "Missing"} · Active documents: {app.documents.filter((d) => d.is_current).length}</p>
              </div>
            </div>

            {!isLocked ? (
              <button
                type="button"
                disabled={app.missing_items.length > 0 || submitMutation.isPending}
                onClick={() => submitMutation.mutate()}
                className="rounded-lg px-5 py-2.5 text-sm font-semibold disabled:opacity-50"
                style={{ backgroundColor: "var(--tenant-primary)", color: "var(--tenant-primary-foreground)" }}
              >
                {submitMutation.isPending ? "Submitting..." : "Submit Application for Verification"}
              </button>
            ) : null}
          </div>
        ) : null}

        {/* Footer step controls */}
        <div className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t pt-4" style={{ borderColor: "var(--tenant-border)" }}>
          <button
            type="button"
            disabled={step <= 1}
            onClick={() => setStep((s) => Math.max(1, s - 1))}
            className="rounded-lg border px-4 py-2 text-xs font-semibold disabled:opacity-40"
            style={{ borderColor: "var(--tenant-border)" }}
          >
            Previous
          </button>
          <div className="flex gap-2">
            {!isLocked && step !== 4 && step !== 5 ? (
              <button
                type="button"
                disabled={saveDraftMutation.isPending}
                onClick={() => saveDraftMutation.mutate(undefined)}
                className="rounded-lg border px-4 py-2 text-xs font-semibold"
                style={{ borderColor: "var(--tenant-border)" }}
              >
                {saveDraftMutation.isPending ? "Saving..." : "Save Draft"}
              </button>
            ) : null}
            {step < 7 ? (
              <button
                type="button"
                onClick={() => {
                  if (!isLocked && (step === 1 || step === 2 || step === 3 || step === 6)) {
                    saveDraftMutation.mutate(step + 1);
                  } else {
                    setStep((s) => Math.min(7, s + 1));
                  }
                }}
                className="rounded-lg px-4 py-2 text-xs font-semibold"
                style={{ backgroundColor: "var(--tenant-primary)", color: "var(--tenant-primary-foreground)" }}
              >
                Save &amp; Continue
              </button>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}
