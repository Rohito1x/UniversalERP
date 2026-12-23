"use client";

import { useQuery } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { useAuth } from "@/lib/auth-provider";
import { useTheme } from "@/lib/theme-provider";
import { apiGetActiveModules, apiGetBranding } from "@/services/branding-api";
import type { ActiveModulesResponse, BrandingResponse } from "@/types/branding";

interface BrandingContextValue {
  branding: BrandingResponse | null;
  activeModules: ActiveModulesResponse | null;
  isLoading: boolean;
  refetchBranding: () => Promise<void>;
  refetchModules: () => Promise<void>;
  setPreviewVars: (vars: Record<string, string> | null) => void;
}

const BrandingContext = createContext<BrandingContextValue | null>(null);

const INJECTED_KEYS = new Set([
  "--tenant-primary-hover",
  "--tenant-primary-foreground",
  "--tenant-surface-muted",
  "--tenant-sidebar-text",
  "--tenant-sidebar-muted",
  "--tenant-border",
  "--tenant-text-muted",
  "--tenant-surface",
]);

function applyVariablesToRoot(vars: Record<string, string>, appliedRef: { current: string[] }) {
  const root = document.documentElement.style;
  for (const prevKey of appliedRef.current) {
    root.removeProperty(prevKey);
  }
  const nextKeys: string[] = [];
  for (const [k, v] of Object.entries(vars)) {
    if (k.startsWith("--brand-") || k.startsWith("--tenant-")) {
      root.setProperty(k, v);
      nextKeys.push(k);
    }
  }
  // Harmonize existing Phase 1 token names with dynamic Phase 4 palette
  if (vars["--brand-button-text"]) {
    root.setProperty("--tenant-primary-foreground", vars["--brand-button-text"]);
    nextKeys.push("--tenant-primary-foreground");
  }
  if (vars["--brand-surface"]) {
    root.setProperty("--tenant-surface", vars["--brand-surface"]);
    nextKeys.push("--tenant-surface");
  }
  if (vars["--brand-background"]) {
    root.setProperty("--tenant-surface-muted", vars["--brand-background"]);
    nextKeys.push("--tenant-surface-muted");
  }
  if (vars["--brand-border"]) {
    root.setProperty("--tenant-border", vars["--brand-border"]);
    nextKeys.push("--tenant-border");
  }
  if (vars["--brand-muted"]) {
    root.setProperty("--tenant-text-muted", vars["--brand-muted"]);
    nextKeys.push("--tenant-text-muted");
  }
  if (vars["--brand-sidebar"]) {
    root.setProperty("--tenant-sidebar", vars["--brand-sidebar"]);
    nextKeys.push("--tenant-sidebar");
  }
  if (vars["--brand-sidebar-text"]) {
    root.setProperty("--tenant-sidebar-text", vars["--brand-sidebar-text"]);
    nextKeys.push("--tenant-sidebar-text");
  }
  if (vars["--brand-sidebar-muted"]) {
    root.setProperty("--tenant-sidebar-muted", vars["--brand-sidebar-muted"]);
    nextKeys.push("--tenant-sidebar-muted");
  }
  if (vars["--brand-secondary"]) {
    root.setProperty("--tenant-primary-hover", vars["--brand-secondary"]);
    nextKeys.push("--tenant-primary-hover");
  }
  appliedRef.current = Array.from(new Set([...nextKeys]));
}

function clearRootVariables(appliedRef: { current: string[] }) {
  const root = document.documentElement.style;
  for (const key of appliedRef.current) {
    root.removeProperty(key);
  }
  for (const key of INJECTED_KEYS) {
    root.removeProperty(key);
  }
  appliedRef.current = [];
}

export function BrandingProvider({ children }: { children: ReactNode }) {
  const { accessToken, activeTenantId } = useAuth();
  const { mode } = useTheme();
  const appliedRef = useRef<string[]>([]);
  const [previewVars, setPreviewVars] = useState<Record<string, string> | null>(null);

  const brandingQuery = useQuery({
    queryKey: ["branding", activeTenantId],
    queryFn: () => apiGetBranding(accessToken!),
    enabled: Boolean(accessToken && activeTenantId),
    staleTime: 30_000,
  });

  const modulesQuery = useQuery({
    queryKey: ["modules-active", activeTenantId],
    queryFn: () => apiGetActiveModules(accessToken!),
    enabled: Boolean(accessToken && activeTenantId),
    staleTime: 30_000,
  });

  useEffect(() => {
    setPreviewVars(null);
  }, [activeTenantId]);

  useEffect(() => {
    if (!accessToken || !activeTenantId) {
      clearRootVariables(appliedRef);
      return;
    }
    if (previewVars) {
      applyVariablesToRoot(previewVars, appliedRef);
      return;
    }
    const branding = brandingQuery.data;
    if (!branding) {
      clearRootVariables(appliedRef);
      return;
    }
    const vars = mode === "dark" ? branding.css_variables_dark : branding.css_variables_light;
    applyVariablesToRoot(vars, appliedRef);
  }, [accessToken, activeTenantId, brandingQuery.data, mode, previewVars]);

  const refetchBranding = useCallback(async () => {
    await brandingQuery.refetch();
  }, [brandingQuery]);

  const refetchModules = useCallback(async () => {
    await modulesQuery.refetch();
  }, [modulesQuery]);

  return (
    <BrandingContext.Provider
      value={{
        branding: activeTenantId ? (brandingQuery.data ?? null) : null,
        activeModules: activeTenantId ? (modulesQuery.data ?? null) : null,
        isLoading: brandingQuery.isLoading || modulesQuery.isLoading,
        refetchBranding,
        refetchModules,
        setPreviewVars,
      }}
    >
      {children}
    </BrandingContext.Provider>
  );
}

export function useBranding(): BrandingContextValue {
  const ctx = useContext(BrandingContext);
  if (!ctx) throw new Error("useBranding must be used inside BrandingProvider");
  return ctx;
}
