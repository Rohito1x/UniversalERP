"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

export type ThemeMode = "light" | "dark";
export type ThemePreference = "light" | "dark" | "system";

interface ThemeContextValue {
  mode: ThemeMode;
  preference: ThemePreference;
  toggleMode: () => void;
  setMode: (mode: ThemeMode) => void;
  setPreference: (pref: ThemePreference) => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);
const STORAGE_KEY = "universal-erp-theme-mode";

function resolveSystemMode(): ThemeMode {
  if (typeof window === "undefined") return "light";
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPrefState] = useState<ThemePreference>("system");
  const [mode, setModeState] = useState<ThemeMode>("light");

  const applyResolved = useCallback((next: ThemeMode) => {
    setModeState(next);
    document.documentElement.setAttribute("data-theme", next);
  }, []);

  useEffect(() => {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === "dark" || saved === "light") {
      setPrefState(saved);
      applyResolved(saved);
      return;
    }
    setPrefState("system");
    applyResolved(resolveSystemMode());
  }, [applyResolved]);

  useEffect(() => {
    if (preference !== "system") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = (event: MediaQueryListEvent) => applyResolved(event.matches ? "dark" : "light");
    mq.addEventListener("change", listener);
    return () => mq.removeEventListener("change", listener);
  }, [preference, applyResolved]);

  const setPreference = useCallback(
    (pref: ThemePreference) => {
      setPrefState(pref);
      window.localStorage.setItem(STORAGE_KEY, pref);
      applyResolved(pref === "system" ? resolveSystemMode() : pref);
    },
    [applyResolved],
  );

  const setMode = useCallback(
    (next: ThemeMode) => {
      setPreference(next);
    },
    [setPreference],
  );

  const toggleMode = useCallback(() => {
    setMode(mode === "light" ? "dark" : "light");
  }, [mode, setMode]);

  return (
    <ThemeContext.Provider value={{ mode, preference, toggleMode, setMode, setPreference }}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error("useTheme must be used within ThemeProvider");
  }
  return ctx;
}
