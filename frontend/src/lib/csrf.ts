/**
 * Browser side of the double-submit CSRF protection.
 *
 * The middleware issues a random souly_csrf cookie; every mutating request to
 * the Next.js BFF must echo it in the X-CSRF-Token header.
 */

import { CSRF_COOKIE, CSRF_HEADER, readCookie } from "@/lib/auth-cookies";

export { CSRF_HEADER };

export function readCsrfToken(): string | undefined {
  if (typeof document === "undefined") return undefined;
  return readCookie(document.cookie, CSRF_COOKIE);
}

/** Returns the CSRF token, asking the server to issue one if it is missing. */
export async function ensureCsrfToken(): Promise<string> {
  const existing = readCsrfToken();
  if (existing) return existing;
  try {
    await fetch("/api/auth/csrf", { cache: "no-store", credentials: "same-origin" });
  } catch {
    // The mutation itself will surface a network error.
  }
  return readCsrfToken() ?? "";
}
