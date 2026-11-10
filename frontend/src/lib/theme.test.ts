import { afterEach, describe, expect, it, vi } from "vitest";

import {
  applyThemePreference,
  normalizeThemePreference,
  persistThemePreference,
  readThemePreference,
  resolveTheme,
} from "./theme";

afterEach(() => {
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.style.colorScheme = "";
  document.cookie = "souly-theme=; Path=/; Max-Age=0";
  vi.restoreAllMocks();
});

describe("theme preference", () => {
  it("normalizes only supported explicit values and defaults to system", () => {
    expect(normalizeThemePreference("light")).toBe("light");
    expect(normalizeThemePreference("dark")).toBe("dark");
    expect(normalizeThemePreference("system")).toBe("system");
    expect(normalizeThemePreference("sepia")).toBe("system");
    expect(normalizeThemePreference(undefined)).toBe("system");
  });

  it("writes an explicit theme to the document and persists it in a cookie", () => {
    applyThemePreference("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.documentElement.style.colorScheme).toBe("dark");

    persistThemePreference("dark");
    expect(readThemePreference()).toBe("dark");

    applyThemePreference("system");
    expect(document.documentElement.dataset.theme).toBeUndefined();
    expect(document.documentElement.style.colorScheme).toBe("light");
  });

  it("resolves a system preference from matchMedia", () => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn().mockReturnValue({ matches: true } as MediaQueryList),
    );
    expect(resolveTheme("system")).toBe("dark");
    expect(resolveTheme("light")).toBe("light");
  });
});
