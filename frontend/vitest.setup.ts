import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";

// globals are disabled, so Testing Library's automatic cleanup doesn't register.
afterEach(() => {
  cleanup();
});

// jsdom lacks matchMedia; some components/styles rely on it indirectly.
if (typeof window !== "undefined" && !window.matchMedia) {
  window.matchMedia = ((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

// Recharts/ResponsiveContainer need it; jsdom doesn't implement it.
if (typeof window !== "undefined" && !window.ResizeObserver) {
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  window.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;
}

// Shared next/navigation stub for suites that render a page without declaring
// their own mock (e.g. the analysis page). `vi.hoisted` values cannot be
// exported, so this stays module-local; a stable router instance is returned
// so assertions see the same mock object the component received.
const navigation = vi.hoisted(() => ({
  params: { id: "an-1" },
  router: { push: vi.fn(), replace: vi.fn(), prefetch: vi.fn(), back: vi.fn() },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => navigation.router,
  useParams: () => navigation.params,
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));

beforeEach(() => {
  navigation.router.push.mockClear();
  navigation.router.replace.mockClear();
  navigation.router.prefetch.mockClear();
});
