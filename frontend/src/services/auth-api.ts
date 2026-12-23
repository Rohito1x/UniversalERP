import type { ApiErrorEnvelope } from "@/types/api";
import type { AuthTokenResponse, AuthUser } from "@/types/onboarding";

export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Array<{ field?: string; message: string }>;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Array<{ field?: string; message: string }> = [],
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export async function parseApiResponse<T>(res: Response): Promise<T> {
  if (res.ok) {
    return (await res.json()) as T;
  }
  let envelope: ApiErrorEnvelope | null = null;
  try {
    envelope = (await res.json()) as ApiErrorEnvelope;
  } catch {
    envelope = null;
  }
  if (envelope?.error) {
    throw new ApiRequestError(
      res.status,
      envelope.error.code,
      envelope.error.message,
      envelope.error.details,
    );
  }
  throw new ApiRequestError(res.status, "HTTP_ERROR", `Request failed with status ${res.status}.`);
}

export function authHeaders(accessToken: string | null): Record<string, string> {
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
}

export async function apiRegister(input: {
  full_name: string;
  email: string;
  phone?: string;
  password: string;
}): Promise<AuthUser> {
  const res = await fetch("/api/v1/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return parseApiResponse<AuthUser>(res);
}

export async function apiLogin(input: {
  email: string;
  password: string;
  totp_code?: string;
}): Promise<AuthTokenResponse> {
  const res = await fetch("/api/v1/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ ...input, device_type: "web", device_name: "Web ERP Browser" }),
  });
  return parseApiResponse<AuthTokenResponse>(res);
}

export async function apiRefreshCookie(): Promise<AuthTokenResponse> {
  const res = await fetch("/api/v1/auth/refresh", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({}),
  });
  return parseApiResponse<AuthTokenResponse>(res);
}

export async function apiLogout(accessToken: string | null): Promise<void> {
  await fetch("/api/v1/auth/logout", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", ...authHeaders(accessToken) },
    body: JSON.stringify({}),
  });
}

export async function apiVerifyEmail(token: string): Promise<{ message: string }> {
  const res = await fetch("/api/v1/auth/verify-email", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }),
  });
  return parseApiResponse<{ message: string }>(res);
}

export async function apiForgotPassword(email: string): Promise<{ message: string }> {
  const res = await fetch("/api/v1/auth/forgot-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email }),
  });
  return parseApiResponse<{ message: string }>(res);
}

export async function apiResetPassword(input: {
  token: string;
  new_password: string;
}): Promise<{ message: string }> {
  const res = await fetch("/api/v1/auth/reset-password", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return parseApiResponse<{ message: string }>(res);
}

export interface OtpStatus {
  provider: string;
  configured: boolean;
  sender_configured: boolean;
  otp_length: number;
  otp_ttl_minutes: number;
  resend_cooldown_seconds: number;
  max_attempts: number;
}

export interface OtpRequestResult {
  message: string;
  delivery_status: "sent" | "unconfigured" | "suppressed";
  expires_in_seconds: number;
  resend_after_seconds: number;
}

export interface OtpVerifyResult {
  verified: boolean;
  purpose: "login" | "verify_email" | "password_reset";
  message: string;
  auth: AuthTokenResponse | null;
  reset_token: string | null;
}

export async function apiGetOtpStatus(): Promise<OtpStatus> {
  const res = await fetch("/api/v1/auth/otp/status", { cache: "no-store" });
  return parseApiResponse<OtpStatus>(res);
}

export async function apiRequestEmailOtp(input: {
  email: string;
  purpose: "login" | "verify_email" | "password_reset";
}): Promise<OtpRequestResult> {
  const res = await fetch("/api/v1/auth/otp/request", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  return parseApiResponse<OtpRequestResult>(res);
}

export async function apiVerifyEmailOtp(input: {
  email: string;
  code: string;
  purpose: "login" | "verify_email" | "password_reset";
}): Promise<OtpVerifyResult> {
  const res = await fetch("/api/v1/auth/otp/verify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ ...input, device_type: "web", device_name: "Web ERP Browser" }),
  });
  return parseApiResponse<OtpVerifyResult>(res);
}
