/**
 * Server-only session plumbing for the Next.js BFF.
 *
 * Refresh tokens rotate on every use and the backend treats a second use of a
 * rotated token as theft (it revokes the whole session). A page fires several
 * API calls at once, so concurrent requests carrying the same refresh cookie
 * must share ONE rotation: the first caller performs it and the result is
 * reused for a short grace window, keyed by a hash of the token.
 *
 * Single Next.js instance assumption: with several instances behind a load
 * balancer, use sticky sessions or move this coordination to shared storage.
 *
 * Every backend call is time-bounded (M2): interactive auth calls fail fast,
 * and proxied API calls are bounded above the backend's own longest budget so
 * a legitimate long analysis still completes while a hung backend cannot hold
 * a route handler open forever.
 */

import type { SessionTokens } from "@/lib/auth-cookies";

/** Interactive auth calls: a hung backend becomes a clear error quickly. */
export const AUTH_TIMEOUT_MS = 15_000;
/**
 * Proxied API calls. Above the backend's investigation wall-clock cap
 * (MAX_INVESTIGATION_RUNTIME_SECONDS=600) so a legitimate long run is never cut
 * off, but still finite. Override with SOULY_BACKEND_TIMEOUT_MS.
 */
export const DEFAULT_REQUEST_TIMEOUT_MS = 660_000;

export interface BackendConfig {
  backendUrl: string;
  apiKey: string;
  maxBodyBytes: number;
  isProduction: boolean;
  requestTimeoutMs: number;
  authTimeoutMs: number;
}

export function backendConfig(): BackendConfig {
  const configuredMax = Number(process.env.SOULY_MAX_REQUEST_BYTES ?? "");
  const configuredTimeout = Number(process.env.SOULY_BACKEND_TIMEOUT_MS ?? "");
  const configuredBackend = process.env.SOULY_BACKEND_URL?.trim();
  return {
    // Server-only env. Never NEXT_PUBLIC_*.
    backendUrl:
      configuredBackend ??
      (process.env.NODE_ENV === "production" ? "" : "http://127.0.0.1:8000"),
    apiKey: process.env.SOULY_API_KEY ?? "",
    maxBodyBytes:
      Number.isFinite(configuredMax) && configuredMax > 0 ? configuredMax : 60 * 1024 * 1024,
    isProduction: process.env.NODE_ENV === "production",
    requestTimeoutMs:
      Number.isFinite(configuredTimeout) && configuredTimeout > 0
        ? configuredTimeout
        : DEFAULT_REQUEST_TIMEOUT_MS,
    authTimeoutMs: AUTH_TIMEOUT_MS,
  };
}

export interface BackendJson {
  status: number;
  body: unknown;
  retryAfter?: string | null;
}

/** POSTs JSON to a backend /auth endpoint with the server-side API key. */
export async function postBackendAuth(
  path: string,
  payload: unknown,
  config: BackendConfig,
  clientIp?: string,
  fetchImpl: typeof fetch = fetch,
): Promise<BackendJson> {
  const base = config.backendUrl.replace(/\/+$/, "");
  const headers = new Headers({
    "content-type": "application/json",
    accept: "application/json",
  });
  if (config.apiKey) headers.set("x-api-key", config.apiKey);
  if (clientIp) headers.set("x-forwarded-for", clientIp);
  const response = await fetchImpl(`${base}${path}`, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
    cache: "no-store",
    redirect: "manual",
    signal: AbortSignal.timeout(config.authTimeoutMs),
  });
  let body: unknown = null;
  const raw = await response.text();
  if (raw) {
    try {
      body = JSON.parse(raw);
    } catch {
      body = null;
    }
  }
  return { status: response.status, body, retryAfter: response.headers.get("retry-after") };
}

export type RefreshOutcome =
  | { ok: true; tokens: SessionTokens }
  | { ok: false; rejected: boolean; status: number };

const GRACE_MS = 30_000;
const refreshes = new Map<string, { promise: Promise<RefreshOutcome>; expiresAt: number }>();

async function tokenKey(token: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

function isTokenPair(value: unknown): value is SessionTokens {
  const v = value as Partial<SessionTokens> | null;
  return Boolean(
    v &&
      typeof v.access_token === "string" &&
      typeof v.refresh_token === "string" &&
      typeof v.expires_in === "number",
  );
}

/** Rotates a refresh token once, sharing the result with concurrent callers. */
export async function refreshSession(
  refreshToken: string,
  config: BackendConfig,
  clientIp?: string,
  fetchImpl: typeof fetch = fetch,
): Promise<RefreshOutcome> {
  const key = await tokenKey(refreshToken);
  const now = Date.now();
  for (const [k, entry] of refreshes) {
    if (entry.expiresAt <= now) refreshes.delete(k);
  }
  const existing = refreshes.get(key);
  if (existing) return existing.promise;

  const promise = (async (): Promise<RefreshOutcome> => {
    try {
      const result = await postBackendAuth(
        "/auth/refresh",
        { refresh_token: refreshToken },
        config,
        clientIp,
        fetchImpl,
      );
      if (result.status === 200 && isTokenPair(result.body)) {
        return { ok: true, tokens: result.body };
      }
      // 400/401: the token is invalid, rotated, reused or expired.
      const rejected = result.status === 400 || result.status === 401;
      return { ok: false, rejected, status: result.status };
    } catch {
      return { ok: false, rejected: false, status: 502 };
    }
  })();
  refreshes.set(key, { promise, expiresAt: now + GRACE_MS });
  const outcome = await promise;
  if (!outcome.ok && !outcome.rejected) {
    // Transient failure (backend down): let the next request try again.
    refreshes.delete(key);
  }
  return outcome;
}

/** Test helper. */
export function resetRefreshCoordinator(): void {
  refreshes.clear();
}
