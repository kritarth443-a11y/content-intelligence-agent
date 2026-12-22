"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  ApiClientError,
  fetchAuthMe,
  loginAccount,
  logoutAccount,
  registerAccount,
  setApiCsrfToken,
  setApiWorkspaceId,
  switchWorkspace as apiSwitchWorkspace,
  type ApiAuthMe,
  type ApiLoginRequest,
  type ApiRegisterRequest,
} from "@/lib/api-client";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

export interface AuthContextValue {
  status: AuthStatus;
  auth: ApiAuthMe | null;
  error: string | null;
  refreshAuth: () => Promise<ApiAuthMe | null>;
  login: (payload: ApiLoginRequest) => Promise<ApiAuthMe>;
  register: (payload: ApiRegisterRequest) => Promise<ApiAuthMe>;
  logout: () => Promise<void>;
  switchWorkspace: (workspaceId: string) => Promise<ApiAuthMe>;
  hasPermission: (permission: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export interface AuthProviderProps {
  children: ReactNode;
  initialAuth?: ApiAuthMe | null;
  skipInitialFetch?: boolean;
}

export function AuthProvider({
  children,
  initialAuth = null,
  skipInitialFetch = false,
}: AuthProviderProps) {
  const [status, setStatus] = useState<AuthStatus>(
    initialAuth ? "authenticated" : skipInitialFetch ? "unauthenticated" : "loading",
  );
  const [auth, setAuth] = useState<ApiAuthMe | null>(initialAuth);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialAuth) {
      if (initialAuth.csrf_token) {
        setApiCsrfToken(initialAuth.csrf_token);
      }
      setApiWorkspaceId(initialAuth.active_workspace?.id ?? null);
    }
  }, [initialAuth]);

  const refreshAuth = useCallback(async (): Promise<ApiAuthMe | null> => {
    try {
      const me = await fetchAuthMe();
      if (!me || typeof me !== "object" || !me.user || !Array.isArray(me.workspaces)) {
        throw new Error("Invalid authentication payload.");
      }
      setAuth(me);
      setStatus("authenticated");
      setError(null);
      return me;
    } catch (err) {
      setAuth(null);
      setApiCsrfToken(null);
      setApiWorkspaceId(null);
      setStatus("unauthenticated");
      if (err instanceof ApiClientError && err.statusCode === 401) {
        setError(null);
      } else {
        setError(err instanceof Error ? err.message : "Unable to verify session status.");
      }
      return null;
    }
  }, []);

  useEffect(() => {
    if (initialAuth || skipInitialFetch) {
      return;
    }
    let active = true;
    void (async () => {
      try {
        const me = await fetchAuthMe();
        if (!active) {
          return;
        }
        if (!me || typeof me !== "object" || !me.user || !Array.isArray(me.workspaces)) {
          throw new Error("Invalid authentication payload.");
        }
        setAuth(me);
        setStatus("authenticated");
        setError(null);
      } catch (err) {
        if (!active) {
          return;
        }
        setAuth(null);
        setApiCsrfToken(null);
        setApiWorkspaceId(null);
        setStatus("unauthenticated");
        if (err instanceof ApiClientError && err.statusCode === 401) {
          setError(null);
        } else {
          setError(err instanceof Error ? err.message : "Unable to verify session status.");
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [initialAuth, skipInitialFetch]);

  const login = useCallback(async (payload: ApiLoginRequest): Promise<ApiAuthMe> => {
    const me = await loginAccount(payload);
    setAuth(me);
    setStatus("authenticated");
    setError(null);
    return me;
  }, []);

  const register = useCallback(async (payload: ApiRegisterRequest): Promise<ApiAuthMe> => {
    const me = await registerAccount(payload);
    setAuth(me);
    setStatus("authenticated");
    setError(null);
    return me;
  }, []);

  const logout = useCallback(async (): Promise<void> => {
    try {
      await logoutAccount();
    } finally {
      setAuth(null);
      setStatus("unauthenticated");
      setError(null);
    }
  }, []);

  const switchWorkspace = useCallback(async (workspaceId: string): Promise<ApiAuthMe> => {
    const me = await apiSwitchWorkspace(workspaceId);
    setAuth(me);
    setStatus("authenticated");
    setError(null);
    return me;
  }, []);

  const hasPermission = useCallback(
    (permission: string): boolean => {
      if (!auth) {
        return false;
      }
      return auth.permissions.includes(permission);
    },
    [auth],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      auth,
      error,
      refreshAuth,
      login,
      register,
      logout,
      switchWorkspace,
      hasPermission,
    }),
    [status, auth, error, refreshAuth, login, register, logout, switchWorkspace, hasPermission],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside an AuthProvider.");
  }
  return ctx;
}

export function useOptionalAuth(): AuthContextValue | null {
  return useContext(AuthContext);
}
