import { authHeaders, parseApiResponse } from "@/services/auth-api";
import type {
  AdminApplicationDetail,
  AdminApplicationListResponse,
  BusinessDocument,
  LogoInfo,
  OnboardingApplication,
  OnboardingStatusResponse,
  ReferenceDataResponse,
} from "@/types/onboarding";

export async function fetchReferenceData(token: string): Promise<ReferenceDataResponse> {
  const res = await fetch("/api/v1/onboarding/reference-data", {
    headers: authHeaders(token),
    cache: "no-store",
  });
  return parseApiResponse<ReferenceDataResponse>(res);
}

export async function createOnboardingApp(
  token: string,
  payload: {
    legal_name: string;
    country_id: string;
    business_type: string;
    primary_industry_id?: string | null;
    owner_information?: Record<string, unknown>;
  },
): Promise<OnboardingApplication> {
  const res = await fetch("/api/v1/onboarding/applications", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(payload),
  });
  return parseApiResponse<OnboardingApplication>(res);
}

export async function fetchMyOnboardingApp(token: string): Promise<OnboardingApplication> {
  const res = await fetch("/api/v1/onboarding/applications/me", {
    headers: authHeaders(token),
    cache: "no-store",
  });
  return parseApiResponse<OnboardingApplication>(res);
}

export async function saveOnboardingDraft(
  token: string,
  payload: Record<string, unknown>,
): Promise<OnboardingApplication> {
  const res = await fetch("/api/v1/onboarding/applications/me", {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(payload),
  });
  return parseApiResponse<OnboardingApplication>(res);
}

export async function submitOnboardingApp(token: string): Promise<OnboardingApplication> {
  const res = await fetch("/api/v1/onboarding/applications/me/submit", {
    method: "POST",
    headers: authHeaders(token),
  });
  return parseApiResponse<OnboardingApplication>(res);
}

export async function fetchMyOnboardingStatus(token: string): Promise<OnboardingStatusResponse> {
  const res = await fetch("/api/v1/onboarding/applications/me/status", {
    headers: authHeaders(token),
    cache: "no-store",
  });
  return parseApiResponse<OnboardingStatusResponse>(res);
}

export async function uploadLogoWithProgress(
  token: string,
  formData: FormData,
  onProgress: (percent: number) => void,
): Promise<LogoInfo> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/v1/onboarding/logo");
    xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable) onProgress(Math.round((ev.loaded / ev.total) * 100));
    };
    xhr.onload = () => {
      try {
        const json = JSON.parse(xhr.responseText);
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(json as LogoInfo);
        } else {
          reject(new Error(json?.error?.message || `Upload failed (${xhr.status})`));
        }
      } catch {
        reject(new Error(`Upload failed (${xhr.status})`));
      }
    };
    xhr.onerror = () => reject(new Error("Network error while uploading logo."));
    xhr.send(formData);
  });
}

export async function deleteMyLogo(token: string): Promise<void> {
  const res = await fetch("/api/v1/onboarding/logo", {
    method: "DELETE",
    headers: authHeaders(token),
  });
  await parseApiResponse<{ message: string }>(res);
}

export async function uploadDocumentWithProgress(
  token: string,
  formData: FormData,
  onProgress: (percent: number) => void,
): Promise<BusinessDocument> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/v1/onboarding/documents");
    xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable) onProgress(Math.round((ev.loaded / ev.total) * 100));
    };
    xhr.onload = () => {
      try {
        const json = JSON.parse(xhr.responseText);
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(json as BusinessDocument);
        } else {
          reject(new Error(json?.error?.message || `Upload failed (${xhr.status})`));
        }
      } catch {
        reject(new Error(`Upload failed (${xhr.status})`));
      }
    };
    xhr.onerror = () => reject(new Error("Network error while uploading document."));
    xhr.send(formData);
  });
}

export async function deleteMyDocument(token: string, documentId: string): Promise<void> {
  const res = await fetch(`/api/v1/onboarding/documents/${documentId}`, {
    method: "DELETE",
    headers: authHeaders(token),
  });
  await parseApiResponse<{ message: string }>(res);
}

export async function downloadAuthenticatedBlob(token: string, url: string, filename: string): Promise<void> {
  const res = await fetch(url, { headers: authHeaders(token) });
  if (!res.ok) throw new Error(`Download failed (${res.status}).`);
  const blob = await res.blob();
  const objUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objUrl;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(objUrl), 10_000);
}

// --- Platform Administrator APIs ---

export async function adminListApplications(
  token: string,
  params: {
    status?: string;
    country_id?: string;
    industry_id?: string;
    search?: string;
    page?: number;
    page_size?: number;
  },
): Promise<AdminApplicationListResponse> {
  const qs = new URLSearchParams();
  if (params.status) qs.set("status", params.status);
  if (params.country_id) qs.set("country_id", params.country_id);
  if (params.industry_id) qs.set("industry_id", params.industry_id);
  if (params.search) qs.set("search", params.search);
  qs.set("page", String(params.page ?? 1));
  qs.set("page_size", String(params.page_size ?? 20));
  const res = await fetch(`/api/v1/admin/onboarding/applications?${qs.toString()}`, {
    headers: authHeaders(token),
    cache: "no-store",
  });
  return parseApiResponse<AdminApplicationListResponse>(res);
}

export async function adminGetApplication(
  token: string,
  applicationId: string,
): Promise<AdminApplicationDetail> {
  const res = await fetch(`/api/v1/admin/onboarding/applications/${applicationId}`, {
    headers: authHeaders(token),
    cache: "no-store",
  });
  return parseApiResponse<AdminApplicationDetail>(res);
}

export async function adminPostAction(
  token: string,
  url: string,
  body?: Record<string, unknown>,
): Promise<AdminApplicationDetail> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(body ?? {}),
  });
  return parseApiResponse<AdminApplicationDetail>(res);
}

export async function adminDocAction(
  token: string,
  documentId: string,
  action: "approve" | "reject",
  reason?: string,
): Promise<BusinessDocument> {
  const res = await fetch(`/api/v1/admin/onboarding/documents/${documentId}/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(action === "reject" ? { reason } : {}),
  });
  return parseApiResponse<BusinessDocument>(res);
}
