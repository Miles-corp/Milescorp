import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { api, clearCsrf, errorMessage, setCsrf } from "./api";
import type { Me } from "./types";

interface AuthValue {
  me: Me | null;
  loading: boolean;
  error: string | null;
  gateRequired: boolean;
  submitGate: (code: string) => Promise<void>;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  setDevMode: (enabled: boolean) => Promise<void>;
  setTheme: (theme: "light" | "dark") => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [gateRequired, setGateRequired] = useState(false);

  const loadMe = useCallback(async () => {
    try {
      const value = await api.me();
      setCsrf(value.csrf_token);
      setMe(value);
      setError(null);
    } catch {
      clearCsrf();
      setMe(null);
    }
  }, []);

  const refresh = useCallback(async () => {
    await loadMe();
  }, [loadMe]);

  useEffect(() => {
    let alive = true;
    api
      .gateStatus()
      .then(async (gate) => {
        if (!alive) return;
        if (gate.required) {
          setGateRequired(true);
          return;
        }
        try {
          const value = await api.me();
          if (!alive) return;
          setCsrf(value.csrf_token);
          setMe(value);
        } catch {
          if (alive) setMe(null);
        }
      })
      .catch(() => {
        if (alive) setMe(null);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  const submitGate = useCallback(
    async (code: string) => {
      await api.gateEnter(code);
      setGateRequired(false);
      await loadMe();
    },
    [loadMe],
  );

  const login = useCallback(async (username: string, password: string) => {
    setError(null);
    try {
      await api.login(username, password);
      const value = await api.me();
      setMe(value);
    } catch (exc) {
      setError(errorMessage(exc));
      throw exc;
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setMe(null);
    }
  }, []);

  const setDevMode = useCallback(async (enabled: boolean) => {
    await api.setDevMode(enabled);
    setMe((current) =>
      current
        ? { ...current, preferences: { ...current.preferences, dev_mode: enabled } }
        : current,
    );
  }, []);

  const setTheme = useCallback(async (theme: "light" | "dark") => {
    await api.setTheme(theme);
    setMe((current) =>
      current
        ? { ...current, preferences: { ...current.preferences, theme } }
        : current,
    );
  }, []);

  // Le thème suit la préférence du compte ; « clair » est le défaut sobre.
  useEffect(() => {
    const dark = me?.preferences.theme === "dark";
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute("content", dark ? "#0a0d12" : "#f5f7fa");
  }, [me?.preferences.theme]);

  const value = useMemo(
    () => ({
      me,
      loading,
      error,
      gateRequired,
      submitGate,
      login,
      logout,
      refresh,
      setDevMode,
      setTheme,
    }),
    [me, loading, error, gateRequired, submitGate, login, logout, refresh, setDevMode, setTheme],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth doit être utilisé dans AuthProvider");
  return value;
}
