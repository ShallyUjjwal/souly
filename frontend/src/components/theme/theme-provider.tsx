"use client";

import * as React from "react";

import {
  applyThemePreference,
  persistThemePreference,
  readThemePreference,
  resolveTheme,
  type ThemePreference,
} from "@/lib/theme";

interface ThemeContextValue {
  preference: ThemePreference;
  resolved: "light" | "dark";
  setPreference: (preference: ThemePreference) => void;
}

const ThemeContext = React.createContext<ThemeContextValue | null>(null);

export function ThemeProvider({
  children,
  initialPreference = "system",
}: {
  children: React.ReactNode;
  initialPreference?: ThemePreference;
}) {
  const [preference, setPreferenceState] =
    React.useState<ThemePreference>(initialPreference);
  const [resolved, setResolved] = React.useState<"light" | "dark">(() =>
    resolveTheme(initialPreference),
  );

  React.useEffect(() => {
    // The server already painted the correct theme from its cookie. This
    // syncs the client when the cookie changed in another tab.
    const stored = readThemePreference();
    if (stored !== preference) setPreferenceState(stored);
    applyThemePreference(stored);
    setResolved(resolveTheme(stored));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  React.useEffect(() => {
    applyThemePreference(preference);
    persistThemePreference(preference);
    setResolved(resolveTheme(preference));
  }, [preference]);

  React.useEffect(() => {
    if (!window.matchMedia) return;
    const query = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => {
      if (preference === "system") setResolved(query.matches ? "dark" : "light");
    };
    query.addEventListener?.("change", onChange);
    return () => query.removeEventListener?.("change", onChange);
  }, [preference]);

  React.useEffect(() => {
    function onStorage(event: StorageEvent) {
      if (event.key !== "souly-theme") return;
      const stored = readThemePreference();
      setPreferenceState(stored);
      setResolved(resolveTheme(stored));
    }
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const value = React.useMemo(
    () => ({
      preference,
      resolved,
      setPreference: setPreferenceState,
    }),
    [preference, resolved],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const context = React.useContext(ThemeContext);
  if (!context) {
    throw new Error("useTheme must be used inside ThemeProvider");
  }
  return context;
}
