"use client";

import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

import { apiLogin, apiLogout, apiRefreshCookie, apiVerifyEmailOtp } from "@/services/auth-api";
import { apiListMyTenants, apiSwitchTenant } from "@/services/branding-api";
import {
  apiGetPlatformContext,
  apiListMyPlatforms,
  apiSelectPlatform,
  apiSwitchPlatform,
} from "@/services/platform-api";
import type { SwitchTenantResponse, TenantWithMembership } from "@/types/branding";
import type { AuthTokenResponse, AuthUser } from "@/types/onboarding";
import type {
  PlatformContext,
  SelectPlatformResponse,
  UserPlatformMembership,
} from "@/types/platform";

interface AuthContextValue {
  user: AuthUser | null;
  accessToken: string | null;
  activeTenantId: string | null;
  tenants: TenantWithMembership[];
  platforms: UserPlatformMembership[];
  platformContext: PlatformContext | null;
  isLoading: boolean;
  login: (input: { email: string; password: string; totp_code?: string }) => Promise<{
    tokens: AuthTokenResponse;
    platforms: UserPlatformMembership[];
  }>;
  verifyOtpLogin: (input: { email: string; code: string }) => Promise<{
    tokens: AuthTokenResponse;
    platforms: UserPlatformMembership[];
  }>;
  logout: () => Promise<void>;
  refreshSession: () => Promise<void>;
  reloadTenants: () => Promise<TenantWithMembership[]>;
  switchTenant: (tenantId: string) => Promise<SwitchTenantResponse>;
  selectPlatform: (tenantId: string, platformId?: string) => Promise<SelectPlatformResponse>;
  switchPlatform: (tenantId: string, platformId?: string) => Promise<SelectPlatformResponse>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [activeTenantId, setActiveTenantId] = useState<string | null>(null);
  const [tenants, setTenants] = useState<TenantWithMembership[]>([]);
  const [platforms, setPlatforms] = useState<UserPlatformMembership[]>([]);
  const [platformContext, setPlatformContext] = useState<PlatformContext | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const loadPlatformState = useCallback(async (token: string, activeTid: string | null) => {
    try {
      const list = await apiListMyPlatforms(token);
      setPlatforms(list);
      if (activeTid) {
        try {
          const ctx = await apiGetPlatformContext(token);
          setPlatformContext(ctx);
        } catch {
          setPlatformContext(null);
        }
      } else {
        setPlatformContext(null);
      }
      return list;
    } catch {
      setPlatforms([]);
      setPlatformContext(null);
      return [];
    }
  }, []);

  const loadTenants = useCallback(
    async (token: string, currentActive: string | null) => {
      try {
        const list = await apiListMyTenants(token);
        setTenants(list);
        const activeOnly = list.filter((t) => t.status === "active");
        let effectiveTid = currentActive;
        let effectiveToken = token;
        if (!currentActive && activeOnly.length === 1 && activeOnly[0]) {
          const switched = await apiSwitchTenant(token, activeOnly[0].id);
          effectiveToken = switched.access_token;
          effectiveTid = switched.active_tenant.id;
          setAccessToken(effectiveToken);
          setActiveTenantId(effectiveTid);
        }
        const platList = await loadPlatformState(effectiveToken, effectiveTid);
        return { tenants: list, platforms: platList };
      } catch {
        setTenants([]);
        setPlatforms([]);
        setPlatformContext(null);
        return { tenants: [], platforms: [] };
      }
    },
    [loadPlatformState],
  );

  const refreshSession = useCallback(async () => {
    try {
      const tokens = await apiRefreshCookie();
      setAccessToken(tokens.access_token);
      setUser(tokens.user);
      setActiveTenantId(tokens.active_tenant_id);
      await loadTenants(tokens.access_token, tokens.active_tenant_id);
    } catch {
      setAccessToken(null);
      setUser(null);
      setActiveTenantId(null);
      setTenants([]);
      setPlatforms([]);
      setPlatformContext(null);
    } finally {
      setIsLoading(false);
    }
  }, [loadTenants]);

  useEffect(() => {
    void refreshSession();
  }, [refreshSession]);

  const login = useCallback(
    async (input: { email: string; password: string; totp_code?: string }) => {
      const tokens = await apiLogin(input);
      queryClient.clear();
      setAccessToken(tokens.access_token);
      setUser(tokens.user);
      setActiveTenantId(tokens.active_tenant_id);
      const { platforms: platList } = await loadTenants(
        tokens.access_token,
        tokens.active_tenant_id,
      );
      return { tokens, platforms: platList };
    },
    [queryClient, loadTenants],
  );

  const verifyOtpLogin = useCallback(
    async (input: { email: string; code: string }) => {
      const result = await apiVerifyEmailOtp({ ...input, purpose: "login" });
      if (!result.auth) {
        throw new Error(result.message || "OTP sign-in did not return session tokens.");
      }
      const tokens = result.auth;
      queryClient.clear();
      setAccessToken(tokens.access_token);
      setUser(tokens.user);
      setActiveTenantId(tokens.active_tenant_id);
      const { platforms: platList } = await loadTenants(
        tokens.access_token,
        tokens.active_tenant_id,
      );
      return { tokens, platforms: platList };
    },
    [queryClient, loadTenants],
  );

  const logout = useCallback(async () => {
    try {
      await apiLogout(accessToken);
    } finally {
      setAccessToken(null);
      setUser(null);
      setActiveTenantId(null);
      setTenants([]);
      setPlatforms([]);
      setPlatformContext(null);
      queryClient.clear();
    }
  }, [accessToken, queryClient]);

  const reloadTenants = useCallback(async () => {
    if (!accessToken) return [];
    const { tenants: list } = await loadTenants(accessToken, activeTenantId);
    return list;
  }, [accessToken, activeTenantId, loadTenants]);

  const switchTenant = useCallback(
    async (tenantId: string) => {
      if (!accessToken) {
        throw new Error("Authentication required to switch workspace.");
      }
      const switched = await apiSwitchTenant(accessToken, tenantId);
      // Clear cached queries immediately so zero data from the previous tenant lingers.
      queryClient.clear();
      setAccessToken(switched.access_token);
      setActiveTenantId(switched.active_tenant.id);
      await loadPlatformState(switched.access_token, switched.active_tenant.id);
      return switched;
    },
    [accessToken, queryClient, loadPlatformState],
  );

  const selectPlatform = useCallback(
    async (tenantId: string, platformId?: string) => {
      if (!accessToken) {
        throw new Error("Authentication required to select platform.");
      }
      const res = await apiSelectPlatform(accessToken, {
        tenant_id: tenantId,
        platform_id: platformId,
      });
      queryClient.clear();
      setAccessToken(res.access_token);
      setActiveTenantId(res.context.tenant_id);
      setPlatformContext(res.context);
      return res;
    },
    [accessToken, queryClient],
  );

  const switchPlatform = useCallback(
    async (tenantId: string, platformId?: string) => {
      if (!accessToken) {
        throw new Error("Authentication required to switch platform.");
      }
      const res = await apiSwitchPlatform(accessToken, {
        tenant_id: tenantId,
        platform_id: platformId,
      });
      queryClient.clear();
      setAccessToken(res.access_token);
      setActiveTenantId(res.context.tenant_id);
      setPlatformContext(res.context);
      return res;
    },
    [accessToken, queryClient],
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        accessToken,
        activeTenantId,
        tenants,
        platforms,
        platformContext,
        isLoading,
        login,
        verifyOtpLogin,
        logout,
        refreshSession,
        reloadTenants,
        switchTenant,
        selectPlatform,
        switchPlatform,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
