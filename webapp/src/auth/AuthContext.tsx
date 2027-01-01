import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { apiFetch, buildSession, clearSession, getSession, saveSession, subscribeSession } from "../api/client";
import type { AuthTokens, Session, UserMe, UserSummary } from "../api/types";

interface AuthContextValue {
  session: Session | null;
  user: UserSummary | null;
  me: UserMe | null;
  meLoading: boolean;
  permissions: ReadonlySet<string>;
  isStaff: boolean;
  isCustomer: boolean;
  hasPermission: (permission: string) => boolean;
  loginWithTokens: (tokens: AuthTokens) => Promise<void>;
  reloadMe: () => Promise<UserMe | null>;
  logout: () => Promise<void>;
  logoutAll: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSessionState] = useState<Session | null>(() => getSession());
  const [me, setMe] = useState<UserMe | null>(null);
  const [meLoading, setMeLoading] = useState<boolean>(() => Boolean(getSession()));
  const requestCounter = useRef(0);

  useEffect(() => {
    const unsubscribe = subscribeSession((next) => setSessionState(next));
    return unsubscribe;
  }, []);

  const fetchMe = useCallback(async (): Promise<UserMe | null> => {
    const current = getSession();
    if (!current) {
      setMe(null);
      setMeLoading(false);
      return null;
    }
    const ticket = ++requestCounter.current;
    setMeLoading(true);
    try {
      const data = await apiFetch<UserMe>("/users/me/");
      if (ticket === requestCounter.current) {
        setMe(data);
        // Keep session user summary in sync with the canonical /users/me payload.
        const latest = getSession();
        if (latest) {
          const merged: Session = {
            ...latest,
            user: {
              id: data.id,
              username: data.username,
              phone_number: data.phone_number,
              email: data.email,
              first_name: data.first_name,
              last_name: data.last_name,
              is_staff: data.is_staff,
              customer_id: data.customer_id,
            },
          };
          if (
            latest.user.first_name !== merged.user.first_name ||
            latest.user.last_name !== merged.user.last_name ||
            latest.user.is_staff !== merged.user.is_staff ||
            latest.user.customer_id !== merged.user.customer_id ||
            latest.user.email !== merged.user.email
          ) {
            saveSession(merged);
          }
        }
      }
      return data;
    } catch {
      if (ticket === requestCounter.current) {
        setMe(null);
      }
      return null;
    } finally {
      if (ticket === requestCounter.current) setMeLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!session) {
      requestCounter.current += 1;
      setMe(null);
      setMeLoading(false);
      return;
    }
    void fetchMe();
  }, [session?.access, session?.refresh, session?.user.id, session !== null, fetchMe]); // eslint-disable-line react-hooks/exhaustive-deps

  const loginWithTokens = useCallback(async (tokens: AuthTokens) => {
    saveSession(buildSession(tokens));
  }, []);

  const reloadMe = useCallback(async () => fetchMe(), [fetchMe]);

  const logout = useCallback(async () => {
    const current = getSession();
    try {
      if (current?.refresh) {
        await apiFetch("/auth/logout/", {
          method: "POST",
          auth: "none",
          body: { refresh: current.refresh },
        });
      }
    } catch {
      /* Clearing the local session is still the right outcome. */
    }
    clearSession();
    setMe(null);
  }, []);

  const logoutAll = useCallback(async () => {
    try {
      await apiFetch("/auth/logout-all/", { method: "POST" });
    } catch {
      /* proceed with local cleanup regardless of network outcome */
    }
    clearSession();
    setMe(null);
  }, []);

  const permissions = useMemo(() => new Set(me?.permissions ?? []), [me]);
  const user = session?.user ?? null;
  const isStaff = Boolean(user?.is_staff);
  const isCustomer = Boolean(user?.customer_id);

  const hasPermission = useCallback(
    (permission: string) => Boolean(me?.is_staff) && permissions.has(permission),
    [me?.is_staff, permissions],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      session,
      user,
      me,
      meLoading,
      permissions,
      isStaff,
      isCustomer,
      hasPermission,
      loginWithTokens,
      reloadMe,
      logout,
      logoutAll,
    }),
    [session, user, me, meLoading, permissions, isStaff, isCustomer, hasPermission, loginWithTokens, reloadMe, logout, logoutAll],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
