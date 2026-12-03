"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { usePathname, useRouter } from "next/navigation";

import { ApiError, api, getToken, setToken } from "./api";
import type { Me } from "./types";

type RegisterInput = {
  organization_name: string;
  admin_email: string;
  admin_password: string;
  admin_display_name: string;
  default_currency?: string;
};

type AuthValue = {
  me: Me | null;
  token: string | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (input: RegisterInput) => Promise<void>;
  logout: () => void;
  refresh: () => Promise<void>;
  can: (permission: string) => boolean;
  hasRole: (...roles: string[]) => boolean;
};

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [token, setTokenState] = useState<string | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);

  const loadMe = useCallback(async (activeToken: string) => {
    const profile = await api<Me>("/auth/me", { token: activeToken });
    setMe(profile);
    return profile;
  }, []);

  useEffect(() => {
    const stored = getToken();
    if (!stored) {
      setReady(true);
      return;
    }
    setTokenState(stored);
    loadMe(stored)
      .catch(() => {
        setToken(null);
        setTokenState(null);
        setMe(null);
      })
      .finally(() => setReady(true));
  }, [loadMe]);

  useEffect(() => {
    if (!ready) return;
    if (pathname === "/login") {
      if (me) router.replace("/");
      return;
    }
    if (!me) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [ready, me, pathname, router]);

  const login = useCallback(
    async (email: string, password: string) => {
      const session = await api<{ access_token: string }>("/auth/login", {
        method: "POST",
        body: { email, password },
        token: null,
      });
      setToken(session.access_token);
      setTokenState(session.access_token);
      const profile = await loadMe(session.access_token);
      setMe(profile);
      setReady(true);
    },
    [loadMe],
  );

  const register = useCallback(
    async (input: RegisterInput) => {
      const session = await api<{ access_token: string }>("/auth/register", {
        method: "POST",
        body: input,
        token: null,
      });
      setToken(session.access_token);
      setTokenState(session.access_token);
      await loadMe(session.access_token);
      setReady(true);
    },
    [loadMe],
  );

  const logout = useCallback(() => {
    setToken(null);
    setTokenState(null);
    setMe(null);
    router.replace("/login");
  }, [router]);

  const refresh = useCallback(async () => {
    const stored = getToken();
    if (!stored) return;
    try {
      await loadMe(stored);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setToken(null);
        setTokenState(null);
        setMe(null);
      }
    }
  }, [loadMe]);

  const value = useMemo<AuthValue>(
    () => ({
      me,
      token,
      ready,
      login,
      register,
      logout,
      refresh,
      can: (permission: string) => Boolean(me?.permissions.includes(permission)),
      hasRole: (...roles: string[]) =>
        Boolean(me && roles.some((role) => me.roles.includes(role))),
    }),
    [me, token, ready, login, register, logout, refresh],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
