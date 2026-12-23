"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { useAuth } from "@/lib/auth-provider";
import {
  apiForgotPassword,
  apiGetOtpStatus,
  apiRegister,
  apiRequestEmailOtp,
  apiResetPassword,
  apiVerifyEmail,
  apiVerifyEmailOtp,
  ApiRequestError,
  type OtpStatus,
} from "@/services/auth-api";

type Tab = "login" | "otp" | "register" | "verify" | "forgot";

const loginSchema = z.object({
  email: z.string().email("Enter a valid email address."),
  password: z.string().min(1, "Password is required."),
  totp_code: z.string().optional(),
});

const registerSchema = z.object({
  full_name: z.string().min(2, "Full name is required."),
  email: z.string().email("Enter a valid email address."),
  phone: z.string().optional(),
  password: z
    .string()
    .min(10, "Password must be at least 10 characters.")
    .regex(/[A-Z]/, "Include an uppercase letter.")
    .regex(/[a-z]/, "Include a lowercase letter.")
    .regex(/[0-9]/, "Include a number."),
});

const verifySchema = z.object({
  token: z.string().min(16, "Enter the verification token."),
});

const forgotSchema = z.object({
  email: z.string().email("Enter a valid email address."),
});

export default function AuthPage() {
  const router = useRouter();
  const { user, login, verifyOtpLogin } = useAuth();
  const [tab, setTab] = useState<Tab>("login");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [needsMfa, setNeedsMfa] = useState(false);
  const [otpStatus, setOtpStatus] = useState<OtpStatus | null>(null);
  const [otpEmail, setOtpEmail] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [otpPurpose, setOtpPurpose] = useState<"login" | "verify_email" | "password_reset">(
    "login",
  );
  const [otpResetToken, setOtpResetToken] = useState<string | null>(null);
  const [otpNewPassword, setOtpNewPassword] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [otpBusy, setOtpBusy] = useState(false);
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    void apiGetOtpStatus()
      .then(setOtpStatus)
      .catch(() => setOtpStatus(null));
  }, []);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearInterval(timer);
  }, [cooldown]);

  const handleSendOtp = async () => {
    setErrorMsg(null);
    setSuccessMsg(null);
    if (!otpEmail.includes("@")) {
      setErrorMsg("Enter a valid email address.");
      return;
    }
    setOtpBusy(true);
    try {
      const res = await apiRequestEmailOtp({ email: otpEmail.trim(), purpose: otpPurpose });
      if (res.delivery_status === "unconfigured") {
        setErrorMsg(res.message);
      } else {
        setOtpSent(true);
        setCooldown(res.resend_after_seconds);
        setSuccessMsg(res.message);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to send OTP.");
    } finally {
      setOtpBusy(false);
    }
  };

  const handleVerifyOtp = async () => {
    setErrorMsg(null);
    setSuccessMsg(null);
    if (!/^\d{6,8}$/.test(otpCode.trim())) {
      setErrorMsg("Enter the numeric verification code from your email.");
      return;
    }
    setOtpBusy(true);
    try {
      if (otpPurpose === "verify_email") {
        const res = await apiVerifyEmailOtp({
          email: otpEmail.trim(),
          code: otpCode.trim(),
          purpose: "verify_email",
        });
        setSuccessMsg(res.message);
        setOtpCode("");
      } else if (otpPurpose === "password_reset") {
        const res = await apiVerifyEmailOtp({
          email: otpEmail.trim(),
          code: otpCode.trim(),
          purpose: "password_reset",
        });
        if (res.reset_token) {
          setOtpResetToken(res.reset_token);
          setSuccessMsg("OTP verified. Enter your new password below.");
          setOtpCode("");
        } else {
          setErrorMsg("Reset token was not issued.");
        }
      } else {
        const { tokens, platforms } = await verifyOtpLogin({
          email: otpEmail.trim(),
          code: otpCode.trim(),
        });
        setSuccessMsg(`Signed in as ${tokens.user.full_name}.`);
        if (platforms.length === 1 && platforms[0]) {
          router.push(platforms[0].platform.dashboard_route || "/dashboard");
        } else if (platforms.length > 1) {
          router.push("/select-platform");
        } else if (tokens.user.is_platform_admin) {
          router.push("/super-admin");
        } else {
          router.push("/onboarding");
        }
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "OTP verification failed.");
    } finally {
      setOtpBusy(false);
    }
  };

  const loginForm = useForm<z.infer<typeof loginSchema>>({ resolver: zodResolver(loginSchema) });
  const regForm = useForm<z.infer<typeof registerSchema>>({
    resolver: zodResolver(registerSchema),
  });
  const verifyForm = useForm<z.infer<typeof verifySchema>>({
    resolver: zodResolver(verifySchema),
  });
  const forgotForm = useForm<z.infer<typeof forgotSchema>>({
    resolver: zodResolver(forgotSchema),
  });

  const handleCompleteOtpPasswordReset = async () => {
    if (!otpResetToken) return;
    setErrorMsg(null);
    setSuccessMsg(null);
    if (otpNewPassword.length < 10) {
      setErrorMsg("New password must be at least 10 characters.");
      return;
    }
    setOtpBusy(true);
    try {
      const res = await apiResetPassword({ token: otpResetToken, new_password: otpNewPassword });
      setSuccessMsg(`${res.message} You can now sign in.`);
      setOtpResetToken(null);
      setOtpNewPassword("");
      setOtpPurpose("login");
      setTab("login");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Password reset failed.");
    } finally {
      setOtpBusy(false);
    }
  };

  const handleLogin = loginForm.handleSubmit(async (values) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const { tokens, platforms } = await login({
        email: values.email,
        password: values.password,
        totp_code: values.totp_code?.trim() || undefined,
      });
      setSuccessMsg(`Signed in as ${tokens.user.full_name}.`);
      if (platforms.length === 1 && platforms[0]) {
        router.push(platforms[0].platform.dashboard_route || "/dashboard");
      } else if (platforms.length > 1) {
        router.push("/select-platform");
      } else if (tokens.user.is_platform_admin) {
        router.push("/super-admin");
      } else {
        router.push("/onboarding");
      }
    } catch (err) {
      if (err instanceof ApiRequestError && err.code === "MFA_REQUIRED") {
        setNeedsMfa(true);
      }
      setErrorMsg(err instanceof Error ? err.message : "Sign in failed.");
    }
  });

  const handleRegister = regForm.handleSubmit(async (values) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      await apiRegister({
        full_name: values.full_name,
        email: values.email,
        phone: values.phone?.trim() || undefined,
        password: values.password,
      });
      setSuccessMsg("Account created. You can now sign in to start business onboarding.");
      setTab("login");
      loginForm.setValue("email", values.email);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Registration failed.");
    }
  });

  const handleVerify = verifyForm.handleSubmit(async (values) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await apiVerifyEmail(values.token.trim());
      setSuccessMsg(res.message);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Verification failed.");
    }
  });

  const handleForgot = forgotForm.handleSubmit(async (values) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const res = await apiForgotPassword(values.email);
      setSuccessMsg(res.message);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Request failed.");
    }
  });

  return (
    <div className="mx-auto max-w-lg space-y-6">
      <div
        className="rounded-xl border p-6"
        style={{
          backgroundColor: "var(--tenant-surface)",
          borderColor: "var(--tenant-border)",
        }}
      >
        <h2 className="text-xl font-semibold tracking-tight">Account Access</h2>
        <p className="mt-1 text-sm" style={{ color: "var(--tenant-text-muted)" }}>
          Authenticated against live <code>/api/v1/auth</code> (Argon2id + JWT + HttpOnly refresh cookie).
        </p>

        {user ? (
          <div
            className="mt-4 rounded-lg border p-3 text-sm"
            style={{
              backgroundColor: "var(--status-ok-bg)",
              color: "var(--status-ok)",
              borderColor: "var(--status-ok)",
            }}
          >
            Currently signed in as <strong>{user.email}</strong>.
          </div>
        ) : null}

        <div className="mt-5 flex flex-wrap gap-2 border-b pb-3" style={{ borderColor: "var(--tenant-border)" }}>
          {(
            [
              ["login", "Sign In"],
              ["otp", "Email OTP"],
              ["register", "Register"],
              ["verify", "Verify Email"],
              ["forgot", "Forgot Password"],
            ] as Array<[Tab, string]>
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => {
                setTab(id);
                setErrorMsg(null);
                setSuccessMsg(null);
              }}
              className="rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors"
              style={
                tab === id
                  ? {
                      backgroundColor: "var(--tenant-primary)",
                      color: "var(--tenant-primary-foreground)",
                    }
                  : {
                      backgroundColor: "var(--tenant-surface-muted)",
                      color: "var(--tenant-text)",
                    }
              }
            >
              {label}
            </button>
          ))}
        </div>

        {errorMsg ? (
          <div
            role="alert"
            className="mt-4 rounded-lg border p-3 text-xs font-medium"
            style={{
              backgroundColor: "var(--status-error-bg)",
              color: "var(--status-error)",
              borderColor: "var(--status-error)",
            }}
          >
            {errorMsg}
          </div>
        ) : null}
        {successMsg ? (
          <div
            role="status"
            className="mt-4 rounded-lg border p-3 text-xs font-medium"
            style={{
              backgroundColor: "var(--status-ok-bg)",
              color: "var(--status-ok)",
              borderColor: "var(--status-ok)",
            }}
          >
            {successMsg}
          </div>
        ) : null}

        {tab === "login" ? (
          <form onSubmit={handleLogin} className="mt-5 space-y-4">
            <label className="block text-sm">
              <span className="font-medium">Email address</span>
              <input
                type="email"
                {...loginForm.register("email")}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                placeholder="owner@business.com"
              />
              {loginForm.formState.errors.email ? (
                <span className="text-xs text-red-600">{loginForm.formState.errors.email.message}</span>
              ) : null}
            </label>
            <label className="block text-sm">
              <span className="font-medium">Password</span>
              <input
                type="password"
                {...loginForm.register("password")}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
              />
            </label>
            {needsMfa ? (
              <label className="block text-sm">
                <span className="font-medium">TOTP Code (MFA)</span>
                <input
                  type="text"
                  {...loginForm.register("totp_code")}
                  className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                  placeholder="6-digit code"
                />
              </label>
            ) : null}
            <button
              type="submit"
              disabled={loginForm.formState.isSubmitting}
              className="w-full rounded-lg py-2.5 text-sm font-semibold disabled:opacity-60"
              style={{
                backgroundColor: "var(--tenant-primary)",
                color: "var(--tenant-primary-foreground)",
              }}
            >
              {loginForm.formState.isSubmitting ? "Signing in..." : "Sign In"}
            </button>
          </form>
        ) : null}

        {tab === "register" ? (
          <form onSubmit={handleRegister} className="mt-5 space-y-4">
            <label className="block text-sm">
              <span className="font-medium">Full name</span>
              <input
                type="text"
                {...regForm.register("full_name")}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
              />
              {regForm.formState.errors.full_name ? (
                <span className="text-xs text-red-600">{regForm.formState.errors.full_name.message}</span>
              ) : null}
            </label>
            <label className="block text-sm">
              <span className="font-medium">Email address</span>
              <input
                type="email"
                {...regForm.register("email")}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
              />
              {regForm.formState.errors.email ? (
                <span className="text-xs text-red-600">{regForm.formState.errors.email.message}</span>
              ) : null}
            </label>
            <label className="block text-sm">
              <span className="font-medium">Phone number (optional)</span>
              <input
                type="tel"
                {...regForm.register("phone")}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                placeholder="+97798XXXXXXXX"
              />
            </label>
            <label className="block text-sm">
              <span className="font-medium">Password</span>
              <input
                type="password"
                {...regForm.register("password")}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
              />
              {regForm.formState.errors.password ? (
                <span className="text-xs text-red-600">{regForm.formState.errors.password.message}</span>
              ) : null}
            </label>
            <button
              type="submit"
              disabled={regForm.formState.isSubmitting}
              className="w-full rounded-lg py-2.5 text-sm font-semibold disabled:opacity-60"
              style={{
                backgroundColor: "var(--tenant-primary)",
                color: "var(--tenant-primary-foreground)",
              }}
            >
              {regForm.formState.isSubmitting ? "Creating account..." : "Create Account"}
            </button>
          </form>
        ) : null}

        {tab === "verify" ? (
          <form onSubmit={handleVerify} className="mt-5 space-y-4">
            <label className="block text-sm">
              <span className="font-medium">Verification token</span>
              <input
                type="text"
                {...verifyForm.register("token")}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
              />
            </label>
            <button
              type="submit"
              disabled={verifyForm.formState.isSubmitting}
              className="w-full rounded-lg py-2.5 text-sm font-semibold"
              style={{
                backgroundColor: "var(--tenant-primary)",
                color: "var(--tenant-primary-foreground)",
              }}
            >
              Verify Email
            </button>
          </form>
        ) : null}

        {tab === "otp" ? (
          <div className="mt-5 space-y-4">
            {otpStatus && !otpStatus.configured ? (
              <div
                className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900"
              >
                Brevo email delivery is not configured yet. Add <code>BREVO_API_KEY</code> and{" "}
                <code>BREVO_SENDER_EMAIL</code> to your server <code>.env</code> and restart the
                backend to send live OTP emails.
              </div>
            ) : null}

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => {
                  setOtpPurpose("login");
                  setOtpResetToken(null);
                }}
                className={`rounded-md border px-3 py-1 text-xs font-medium ${
                  otpPurpose === "login" ? "border-blue-600 bg-blue-50 text-blue-700" : ""
                }`}
              >
                Sign In with OTP
              </button>
              <button
                type="button"
                onClick={() => {
                  setOtpPurpose("verify_email");
                  setOtpResetToken(null);
                }}
                className={`rounded-md border px-3 py-1 text-xs font-medium ${
                  otpPurpose === "verify_email" ? "border-blue-600 bg-blue-50 text-blue-700" : ""
                }`}
              >
                Verify Email
              </button>
              <button
                type="button"
                onClick={() => {
                  setOtpPurpose("password_reset");
                  setOtpResetToken(null);
                }}
                className={`rounded-md border px-3 py-1 text-xs font-medium ${
                  otpPurpose === "password_reset" ? "border-blue-600 bg-blue-50 text-blue-700" : ""
                }`}
              >
                Reset Password
              </button>
            </div>

            <label className="block text-sm">
              <span className="font-medium">Email address</span>
              <input
                type="email"
                value={otpEmail}
                onChange={(e) => setOtpEmail(e.target.value)}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                placeholder="owner@business.com"
              />
            </label>

            <button
              type="button"
              disabled={otpBusy || cooldown > 0}
              onClick={() => void handleSendOtp()}
              className="w-full rounded-lg border py-2 text-sm font-semibold disabled:opacity-60"
              style={{ borderColor: "var(--tenant-border)" }}
            >
              {cooldown > 0
                ? `Resend OTP in ${cooldown}s`
                : otpSent
                  ? "Resend OTP Code"
                  : "Send OTP Code via Brevo"}
            </button>

            <label className="block text-sm">
              <span className="font-medium">
                {otpStatus ? `${otpStatus.otp_length}-digit` : "6-digit"} Verification Code
              </span>
              <input
                type="text"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={8}
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, ""))}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-center font-mono text-lg tracking-[0.4em]"
                placeholder="000000"
              />
            </label>

            <button
              type="button"
              disabled={otpBusy || otpCode.length < 6}
              onClick={() => void handleVerifyOtp()}
              className="w-full rounded-lg py-2.5 text-sm font-semibold disabled:opacity-60"
              style={{
                backgroundColor: "var(--tenant-primary)",
                color: "var(--tenant-primary-foreground)",
              }}
            >
              {otpPurpose === "verify_email"
                ? "Verify Email Code"
                : otpPurpose === "password_reset"
                  ? "Verify Reset Code"
                  : "Verify & Sign In"}
            </button>

            {otpResetToken ? (
              <div className="space-y-3 rounded-lg border p-3" style={{ borderColor: "var(--tenant-border)" }}>
                <label className="block text-sm">
                  <span className="font-medium">New password (min 10 characters)</span>
                  <input
                    type="password"
                    value={otpNewPassword}
                    onChange={(e) => setOtpNewPassword(e.target.value)}
                    className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
                  />
                </label>
                <button
                  type="button"
                  disabled={otpBusy || otpNewPassword.length < 10}
                  onClick={() => void handleCompleteOtpPasswordReset()}
                  className="w-full rounded-lg bg-emerald-600 py-2 text-sm font-semibold text-white disabled:opacity-60"
                >
                  Save New Password
                </button>
              </div>
            ) : null}
          </div>
        ) : null}

        {tab === "forgot" ? (
          <form onSubmit={handleForgot} className="mt-5 space-y-4">
            <label className="block text-sm">
              <span className="font-medium">Email address</span>
              <input
                type="email"
                {...forgotForm.register("email")}
                className="mt-1 w-full rounded-lg border bg-transparent px-3 py-2 text-sm"
              />
            </label>
            <button
              type="submit"
              disabled={forgotForm.formState.isSubmitting}
              className="w-full rounded-lg py-2.5 text-sm font-semibold"
              style={{
                backgroundColor: "var(--tenant-primary)",
                color: "var(--tenant-primary-foreground)",
              }}
            >
              Request Password Reset
            </button>
          </form>
        ) : null}
      </div>
    </div>
  );
}
