import type { NextRequest } from "next/server";

import {
  ACCESS_COOKIE,
  ACCESS_REFRESH_MARGIN_SECONDS,
  clearSessionCookieHeaders,
  clientAddress,
  csrfValid,
  isMutation,
  readCookie,
  REFRESH_COOKIE,
  secondsUntilExpiry,
  serializeCookie,
  sessionCookieHeaders,
} from "@/lib/auth-cookies";
import {
  AUTH_TIMEOUT_MS,
  backendConfig,
  refreshSession,
  type BackendConfig,
} from "@/lib/auth-session";
import { GUEST_COOKIE, guestCookieFrom, proxyBackendRequest } from "@/lib/backend-proxy";
import {
  createGuestBootstrapCoordinator,
  guestBootstrapKeyFrom,
} from "@/lib/guest-bootstrap";
import { WORKSPACE_COOKIE } from "@/lib/workspace";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type RouteContext = { params: Promise<{ path: string[] }> };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const RETRYABLE_AUTH_CODES = new Set(["TOKEN_EXPIRED", "UNAUTHORIZED"]);

// One module-level coordinator means every concurrent request from the same
// browser bootstrap key shares the first POST /guest/session.
const guestBootstraps = createGuestBootstrapCoordinator();

function guestEnabled(): boolean {
  return process.env.SOULY_GUEST_ACCESS === "true";
}

/**
 * Creates the first guest session for this browser before the page's data
 * requests run, so a visitor sees the workspace instead of an auth error.
 * The cookie is HttpOnly and only the guest cookie is ever forwarded.
 */
async function createGuestCookie(config: BackendConfig): Promise<string | undefined> {
  const base = config.backendUrl.replace(/\/+$/, "");
  if (!base) return undefined;
  const headers = new Headers({ "content-type": "application/json" });
  if (config.apiKey) headers.set("x-api-key", config.apiKey);
  try {
    const response = await fetch(`${base}/guest/session`, {
      method: "POST",
      headers,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(AUTH_TIMEOUT_MS),
    });
    if (!response.ok) return undefined;
    const raw =
      (response.headers as Headers & { getSetCookie?: () => string[] }).getSetCookie?.() ?? [];
    for (const cookie of raw) {
      const match = cookie.match(new RegExp(`^${GUEST_COOKIE}=([^;]+)`));
      if (match) return `${GUEST_COOKIE}=${match[1]}`;
    }
  } catch {
    // Backend unavailable: the proxied request will surface its own error.
  }
  return undefined;
}

function forbidden(code: string, message: string): Response {
  return new Response(JSON.stringify({ error: { code, message } }), {
    status: 403,
    headers: {
      "content-type": "application/json",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
    },
  });
}

async function authErrorCode(response: Response): Promise<string | undefined> {
  if (response.status !== 401) return undefined;
  try {
    const body = (await response.clone().json()) as { error?: { code?: string } } | null;
    return body?.error?.code;
  } catch {
    return undefined;
  }
}

async function handle(request: NextRequest, context: RouteContext): Promise<Response> {
  const { path } = await context.params;
  const method = request.method.toUpperCase();

  // Cookie-authenticated mutations need the double-submit CSRF token. The
  // proxy also rejects foreign Origins (defence in depth).
  if (isMutation(method) && !csrfValid(request)) {
    return forbidden(
      "CSRF_TOKEN_INVALID",
      "Your security token is missing or expired. Reload the page and try again.",
    );
  }

  const config = backendConfig();
  const cookieHeader = request.headers.get("cookie");
  const clientIp = clientAddress(request);
  const setCookies: string[] = [];

  let accessToken = readCookie(cookieHeader, ACCESS_COOKIE);
  const refreshToken = readCookie(cookieHeader, REFRESH_COOKIE);
  let authError = false;
  let refreshed = false;

  async function doRefresh(): Promise<boolean> {
    if (!refreshToken) return false;
    const outcome = await refreshSession(refreshToken, config, clientIp);
    refreshed = true;
    if (outcome.ok) {
      accessToken = outcome.tokens.access_token;
      setCookies.push(...sessionCookieHeaders(outcome.tokens));
      return true;
    }
    if (outcome.rejected) {
      // The session is over (expired, revoked or reused): forget it so the
      // browser can sign in again instead of looping.
      setCookies.push(...clearSessionCookieHeaders());
      accessToken = undefined;
    }
    // A session existed but could not be renewed: fail closed, never guest.
    authError = !accessToken;
    return false;
  }

  if (refreshToken && secondsUntilExpiry(accessToken) < ACCESS_REFRESH_MARGIN_SECONDS) {
    await doRefresh();
  } else if (accessToken && !refreshToken && secondsUntilExpiry(accessToken) <= 0) {
    setCookies.push(...clearSessionCookieHeaders());
    accessToken = undefined;
    authError = true;
  }

  const workspaceParam =
    request.headers.get("x-workspace-id") ?? request.cookies.get(WORKSPACE_COOKIE)?.value ?? "";
  const workspaceId = UUID.test(workspaceParam) ? workspaceParam : undefined;

  let guestCookie = guestCookieFrom(cookieHeader);
  let bootstrapped = false;
  const bootstrapKey = guestBootstrapKeyFrom(request);
  if (
    !guestCookie &&
    !accessToken &&
    !refreshToken &&
    !authError &&
    guestEnabled() &&
    bootstrapKey
  ) {
    guestCookie = await guestBootstraps.run(bootstrapKey, () => createGuestCookie(config));
    bootstrapped = Boolean(guestCookie);
  }

  // Buffer the body once so the request can be replayed after a refresh.
  const body = isMutation(method) ? await request.arrayBuffer() : undefined;
  const build = () => new Request(request.url, { method, headers: request.headers, body });

  const send = () =>
    proxyBackendRequest(build(), path, {
      ...config,
      accessToken,
      workspaceId,
      guestCookie,
      authError,
      clientIp,
    });

  let response = await send();

  if (accessToken && !refreshed && refreshToken) {
    const code = await authErrorCode(response);
    if (code && RETRYABLE_AUTH_CODES.has(code)) {
      // e.g. backend restarted with a new signing key, or clock skew.
      await doRefresh();
      response = await send();
    }
  }
  if (response.status === 401 && accessToken && !setCookies.length) {
    const code = await authErrorCode(response);
    if (code && RETRYABLE_AUTH_CODES.has(code)) setCookies.push(...clearSessionCookieHeaders());
  }

  for (const cookie of setCookies) response.headers.append("set-cookie", cookie);
  if (bootstrapped && guestCookie) {
    const [, value] = guestCookie.split("=", 2);
    response.headers.append(
      "set-cookie",
      serializeCookie(GUEST_COOKIE, decodeURIComponent(value ?? ""), { httpOnly: true }),
    );
  }
  if (
    bootstrapKey &&
    path.length === 2 &&
    path[0] === "guest" &&
    path[1] === "session" &&
    method !== "GET"
  ) {
    // Explicit start/reset/delete may have changed the browser cookie; never
    // let the short bootstrap cache resurrect the previous session.
    guestBootstraps.forget(bootstrapKey);
  }
  return response;
}

export const GET = handle;
export const HEAD = handle;
export const POST = handle;
export const PUT = handle;
export const PATCH = handle;
export const DELETE = handle;
