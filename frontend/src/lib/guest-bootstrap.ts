/**
 * Browser-scoped guest bootstrap coordination.
 *
 * The BFF may receive several concurrent data requests from one first page
 * load, all with no guest cookie. Each request sends the same per-tab key so
 * the server can share one in-flight POST /guest/session instead of minting a
 * session per request. The key is not a credential: it only groups requests
 * within one browser tab, and a real guest cookie always takes precedence.
 */

export const GUEST_BOOTSTRAP_HEADER = "x-souly-guest-bootstrap";

const STORAGE_KEY = "souly.guest.bootstrap-key";
const KEY_PATTERN = /^[A-Za-z0-9_-]{8,128}$/;
let memoryKey: string | null = null;

function randomKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `guest-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

/** Stable for this tab, so concurrent requests share one bootstrap key. */
export function guestBootstrapKey(): string {
  if (typeof window === "undefined") return "";
  try {
    const existing = window.sessionStorage.getItem(STORAGE_KEY);
    if (existing && KEY_PATTERN.test(existing)) return existing;
  } catch {
    // Storage may be disabled; fall through to a per-module key below.
  }
  const generated = memoryKey ?? randomKey();
  memoryKey = generated;
  try {
    window.sessionStorage.setItem(STORAGE_KEY, generated);
  } catch {
    // Best effort only.
  }
  return generated;
}

/** Read and validate the key sent by the browser. */
export function guestBootstrapKeyFrom(request: Request): string | undefined {
  const value = request.headers.get(GUEST_BOOTSTRAP_HEADER)?.trim();
  return value && KEY_PATTERN.test(value) ? value : undefined;
}

type BootstrapCookie = string | undefined;

interface CoordinatorOptions {
  /** How long a successful cookie remains reusable before the browser stores it. */
  ttlMs?: number;
  now?: () => number;
}

/**
 * Coalesces simultaneous bootstrap loads and briefly caches the resulting
 * cookie. Failures are never cached, so a later request can retry safely.
 */
export function createGuestBootstrapCoordinator({
  ttlMs = 30_000,
  now = Date.now,
}: CoordinatorOptions = {}) {
  const inFlight = new Map<string, Promise<BootstrapCookie>>();
  const recent = new Map<string, { cookie: string; expiresAt: number }>();

  function prune() {
    const current = now();
    for (const [key, entry] of recent) {
      if (entry.expiresAt <= current) recent.delete(key);
    }
    while (recent.size > 256) {
      const oldest = recent.keys().next().value;
      if (oldest === undefined) break;
      recent.delete(oldest);
    }
  }

  return {
    run(key: string, load: () => Promise<BootstrapCookie>): Promise<BootstrapCookie> {
      const cached = recent.get(key);
      if (cached && cached.expiresAt > now()) return Promise.resolve(cached.cookie);
      if (cached) recent.delete(key);

      const existing = inFlight.get(key);
      if (existing) return existing;

      const promise = load()
        .then((cookie) => {
          if (cookie) {
            recent.set(key, { cookie, expiresAt: now() + ttlMs });
            prune();
          }
          return cookie;
        })
        .finally(() => {
          if (inFlight.get(key) === promise) inFlight.delete(key);
        });

      inFlight.set(key, promise);
      return promise;
    },

    /** Drop a cached cookie after an explicit guest-session mutation. */
    forget(key: string) {
      recent.delete(key);
    },
  };
}