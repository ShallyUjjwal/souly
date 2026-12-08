/**
 * Souly session cookies (edge- and node-safe; no Node built-ins).
 *
 * The browser never sees a Souly credential in JavaScript:
 *   - souly_access  short-lived access JWT      HttpOnly, SameSite=Lax
 *   - souly_refresh opaque rotating refresh     HttpOnly, SameSite=Lax
 *   - souly_csrf    double-submit CSRF token    readable by JS, SameSite=Lax
 * All three are Secure in production (override with SOULY_COOKIE_SECURE for a
 * plain-HTTP local production build). Only the Next.js server (BFF) reads the
 * session cookies and turns them into a backend Bearer token.
 */

export const ACCESS_COOKIE = "souly_access";
export const REFRESH_COOKIE = "souly_refresh";
export const CSRF_COOKIE = "souly_csrf";
/** HttpOnly guest-session cookie issued by the backend (see lib/backend-proxy.ts). */
export const GUEST_COOKIE = "souly_guest";
export const CSRF_HEADER = "x-csrf-token";

const CSRF_MAX_AGE = 60 * 60 * 24 * 30;
/** Refresh slightly before the access token expires to absorb clock skew. */
export const ACCESS_REFRESH_MARGIN_SECONDS = 30;

export interface SessionTokens {
  access_token: string;
  refresh_token: string;
  expires_in: number;
  refresh_expires_in?: number | null;
}

export function cookieSecure(): boolean {
  const override = process.env.SOULY_COOKIE_SECURE?.trim().toLowerCase();
  if (override === "true") return true;
  if (override === "false") return false;
  return process.env.NODE_ENV === "production";
}

interface CookieOptions {
  maxAge?: number;
  httpOnly?: boolean;
  sameSite?: "Lax" | "Strict";
  path?: string;
}

/** RFC 6265 cookie serializer for values we generate (token-safe charsets). */
export function serializeCookie(name: string, value: string, options: CookieOptions = {}): string {
  const parts = [`${name}=${encodeURIComponent(value)}`, `Path=${options.path ?? "/"}`];
  if (options.maxAge !== undefined) parts.push(`Max-Age=${Math.max(0, Math.floor(options.maxAge))}`);
  if (options.httpOnly) parts.push("HttpOnly");
  parts.push(`SameSite=${options.sameSite ?? "Lax"}`);
  if (cookieSecure()) parts.push("Secure");
  return parts.join("; ");
}

/** Reads one cookie from a raw Cookie header. */
export function readCookie(header: string | null | undefined, name: string): string | undefined {
  if (!header) return undefined;
  for (const part of header.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(`${name}=`)) {
      const raw = trimmed.slice(name.length + 1);
      try {
        return decodeURIComponent(raw) || undefined;
      } catch {
        return undefined;
      }
    }
  }
  return undefined;
}

export function sessionCookieHeaders(tokens: SessionTokens): string[] {
  const refreshMaxAge =
    typeof tokens.refresh_expires_in === "number" && tokens.refresh_expires_in > 0
      ? tokens.refresh_expires_in
      : 60 * 60 * 24 * 30;
  return [
    serializeCookie(ACCESS_COOKIE, tokens.access_token, {
      httpOnly: true,
      maxAge: Math.max(1, tokens.expires_in),
    }),
    serializeCookie(REFRESH_COOKIE, tokens.refresh_token, {
      httpOnly: true,
      maxAge: refreshMaxAge,
    }),
  ];
}

export function clearSessionCookieHeaders(): string[] {
  return [
    serializeCookie(ACCESS_COOKIE, "", { httpOnly: true, maxAge: 0 }),
    serializeCookie(REFRESH_COOKIE, "", { httpOnly: true, maxAge: 0 }),
  ];
}

export function newCsrfToken(): string {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function csrfCookieHeader(token: string): string {
  return serializeCookie(CSRF_COOKIE, token, { maxAge: CSRF_MAX_AGE });
}

export function csrfCookieOptions() {
  return {
    path: "/",
    sameSite: "lax" as const,
    secure: cookieSecure(),
    httpOnly: false,
    maxAge: CSRF_MAX_AGE,
  };
}

function constantTimeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

/**
 * Double-submit check for cookie-authenticated mutations: the header must echo
 * the souly_csrf cookie. A cross-site page can make the browser send the
 * cookie but cannot read it to set the header.
 */
export function csrfValid(request: Request): boolean {
  const header = request.headers.get(CSRF_HEADER) ?? "";
  const cookie = readCookie(request.headers.get("cookie"), CSRF_COOKIE) ?? "";
  if (header.length < 32 || cookie.length < 32) return false;
  return constantTimeEqual(header, cookie);
}

export function isMutation(method: string): boolean {
  const upper = method.toUpperCase();
  return upper !== "GET" && upper !== "HEAD" && upper !== "OPTIONS";
}

/** Origin (when sent) must match the host the browser used. */
export function sameOriginRequest(request: Request): boolean {
  const origin = request.headers.get("origin");
  if (!origin) return true;
  const requestHost =
    request.headers.get("x-forwarded-host") ??
    request.headers.get("host") ??
    new URL(request.url).host;
  try {
    return new URL(origin).host === requestHost;
  } catch {
    return false;
  }
}

/** Seconds until a JWT's `exp`, without verifying it (the backend verifies). */
export function secondsUntilExpiry(token: string | undefined, nowMs: number = Date.now()): number {
  if (!token) return -1;
  const parts = token.split(".");
  if (parts.length !== 3) return -1;
  try {
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
    const payload = JSON.parse(atob(padded)) as { exp?: unknown };
    if (typeof payload.exp !== "number") return -1;
    return payload.exp - nowMs / 1000;
  } catch {
    return -1;
  }
}

const IPV4 = /^(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$/;
const IPV6 = /^[0-9a-fA-F:.]{2,45}$/;

/** Canonicalizes one address; anything that is not an IP yields undefined. */
export function normalizeClientIp(raw: string | null | undefined): string | undefined {
  const value = raw?.trim();
  if (!value) return undefined;
  let candidate = value;
  if (candidate.startsWith("[")) {
    const end = candidate.indexOf("]");
    if (end < 0) return undefined;
    candidate = candidate.slice(1, end);
  }
  if (IPV4.test(candidate)) return candidate;
  if (candidate.includes(":") && IPV6.test(candidate) && candidate.split(":").length >= 3) {
    return candidate.toLowerCase();
  }
  return undefined;
}

/**
 * The client address vouched for by the nearest trusted proxy.
 *
 * The proxy appends (or replaces) X-Forwarded-For with the address it observed,
 * so the rightmost valid hop is authoritative. A browser-supplied leftmost value
 * must never become a rate-limit identity, and an unparsable value yields
 * undefined so the backend falls back to the socket peer (fail closed).
 */
export function clientAddress(request: Request): string | undefined {
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) {
    const hops = forwarded.split(",");
    for (let i = hops.length - 1; i >= 0; i -= 1) {
      const candidate = normalizeClientIp(hops[i]);
      if (candidate) return candidate;
    }
  }
  return normalizeClientIp(request.headers.get("x-real-ip"));
}
