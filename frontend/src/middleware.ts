import { NextResponse, type NextRequest } from "next/server";

import {
  ACCESS_COOKIE,
  CSRF_COOKIE,
  csrfCookieOptions,
  GUEST_COOKIE,
  newCsrfToken,
  REFRESH_COOKIE,
} from "@/lib/auth-cookies";
import { safeNextPath } from "@/lib/auth";

/**
 * Page gate for Souly's own session cookies.
 *
 * This is a navigation convenience, not the security boundary: the backend
 * verifies the Souly-issued token (signature, issuer, audience, expiry and
 * session revocation) on every API request. Middleware only checks whether a
 * Souly session cookie is present so signed-out visitors land on /login.
 * It also issues the double-submit CSRF cookie used by every mutation.
 */

const PUBLIC_PATHS = [
  "/welcome",
  "/login",
  "/register",
  "/forgot-password",
  "/reset-password",
  "/verify-email",
  "/reports/shared",
  // API route handlers authenticate (and CSRF-check) every request themselves.
  "/api",
];

const AUTH_PAGES = ["/login", "/register", "/forgot-password"];

function guestAccess(): boolean {
  // Guest access is an explicit deployment capability. When it is on, a
  // visitor without a session is a guest principal, not a redirect.
  return process.env.SOULY_GUEST_ACCESS === "true";
}

function matches(pathname: string, base: string): boolean {
  return pathname === base || pathname.startsWith(`${base}/`);
}

function redirectTo(request: NextRequest, pathname: string, next?: string) {
  const url = request.nextUrl.clone();
  url.pathname = pathname;
  url.search = "";
  if (next && next !== "/") url.searchParams.set("next", next);
  return NextResponse.redirect(url);
}

export function middleware(request: NextRequest) {
  const { pathname, search, searchParams } = request.nextUrl;
  const hasSession = Boolean(
    request.cookies.get(ACCESS_COOKIE)?.value || request.cookies.get(REFRESH_COOKIE)?.value,
  );
  const hasGuestCookie = Boolean(request.cookies.get(GUEST_COOKIE)?.value);
  const isPublic = PUBLIC_PATHS.some((base) => matches(pathname, base));

  let response: NextResponse;
  if (pathname === "/" && !hasSession && !hasGuestCookie) {
    // First visit: show the welcome page instead of an immediate sign-in
    // redirect. It offers guest access (when enabled), sign-in and sign-up.
    response = redirectTo(request, "/welcome");
  } else if (pathname === "/welcome" && hasSession) {
    // Signed in: the welcome page has nothing to offer, go to the workspace.
    response = redirectTo(request, "/");
  } else if (!hasSession && !isPublic && !guestAccess()) {
    response = redirectTo(request, "/login", `${pathname}${search}`);
  } else if (
    hasSession &&
    AUTH_PAGES.includes(pathname) &&
    // An expired-session bounce must be able to show the sign-in form even if
    // a stale cookie is still on its way out.
    searchParams.get("expired") !== "1"
  ) {
    // Already signed in: continue to the (validated, same-site) destination.
    response = NextResponse.redirect(new URL(safeNextPath(searchParams.get("next")), request.url));
  } else {
    response = NextResponse.next();
  }

  if (!request.cookies.get(CSRF_COOKIE)?.value) {
    response.cookies.set(CSRF_COOKIE, newCsrfToken(), csrfCookieOptions());
  }
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
