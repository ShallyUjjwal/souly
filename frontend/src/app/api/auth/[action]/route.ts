/**
 * Browser-facing authentication endpoints (the BFF half of Souly auth).
 *
 * The browser posts credentials here; this handler calls the FastAPI /auth/*
 * endpoints with the server-side API key and stores the returned tokens ONLY
 * in HttpOnly cookies. Tokens are never included in a response body, so page
 * JavaScript (and any injected script) cannot read them.
 *
 * Every mutation requires a same-origin request and a valid double-submit
 * CSRF token, including sign-in (prevents login CSRF).
 */

import type { NextRequest } from "next/server";

import {
  CSRF_COOKIE,
  clearSessionCookieHeaders,
  clientAddress,
  csrfCookieHeader,
  csrfValid,
  newCsrfToken,
  readCookie,
  REFRESH_COOKIE,
  sameOriginRequest,
  sessionCookieHeaders,
  type SessionTokens,
} from "@/lib/auth-cookies";
import { backendConfig, postBackendAuth, type BackendJson } from "@/lib/auth-session";
import { reportMissingBackendConfig } from "@/lib/config-diagnostics";
import { WORKSPACE_COOKIE } from "@/lib/workspace";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type RouteContext = { params: Promise<{ action: string }> };

const MAX_BODY_BYTES = 16 * 1024;

/** action -> backend path and the only fields forwarded from the browser. */
const ACTIONS: Record<string, { path: string; fields: string[] }> = {
  login: { path: "/auth/login", fields: ["email", "password"] },
  register: { path: "/auth/register", fields: ["email", "password", "display_name"] },
  logout: { path: "/auth/logout", fields: [] },
  "forgot-password": { path: "/auth/forgot-password", fields: ["email"] },
  "reset-password": { path: "/auth/reset-password", fields: ["token", "new_password"] },
  "verify-email": { path: "/auth/verify-email", fields: ["token"] },
  "resend-verification": { path: "/auth/resend-verification", fields: ["email"] },
};

function json(status: number, body: unknown, setCookies: string[] = [], extra?: HeadersInit): Response {
  const headers = new Headers(extra);
  headers.set("content-type", "application/json");
  headers.set("cache-control", "no-store");
  headers.set("x-content-type-options", "nosniff");
  for (const cookie of setCookies) headers.append("set-cookie", cookie);
  return new Response(body === null ? null : JSON.stringify(body), { status, headers });
}

function error(status: number, code: string, message: string, setCookies: string[] = []): Response {
  return json(status, { error: { code, message } }, setCookies);
}

/** Only the backend's safe error envelope is relayed, never anything else. */
function relayError(result: BackendJson): Response {
  const envelope = (result.body as { error?: { code?: unknown; message?: unknown; details?: unknown } } | null)
    ?.error;
  const code = typeof envelope?.code === "string" ? envelope.code : `HTTP_${result.status}`;
  const message =
    typeof envelope?.message === "string" ? envelope.message : "Authentication failed. Please try again.";
  const body: { error: Record<string, unknown> } = { error: { code, message } };
  if (envelope?.details && typeof envelope.details === "object") body.error.details = envelope.details;
  const status = result.status >= 400 && result.status < 600 ? result.status : 502;
  return json(status, body, [], result.retryAfter ? { "retry-after": result.retryAfter } : undefined);
}

function isSession(value: unknown): value is SessionTokens & { user: unknown } {
  const v = value as Partial<SessionTokens> & { user?: unknown };
  return Boolean(
    v && typeof v.access_token === "string" && typeof v.refresh_token === "string" && v.user,
  );
}

async function readPayload(request: Request, fields: string[]): Promise<Record<string, string> | null> {
  if (fields.length === 0) return {};
  const raw = await request.text();
  if (raw.length > MAX_BODY_BYTES) return null;
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw || "{}");
  } catch {
    return null;
  }
  if (!parsed || typeof parsed !== "object") return null;
  const out: Record<string, string> = {};
  for (const field of fields) {
    const value = (parsed as Record<string, unknown>)[field];
    if (value === undefined || value === null) continue;
    if (typeof value !== "string") return null;
    out[field] = value;
  }
  return out;
}

export async function GET(request: NextRequest, context: RouteContext): Promise<Response> {
  const { action } = await context.params;
  if (action !== "csrf") return error(405, "METHOD_NOT_ALLOWED", "This method is not allowed.");
  // Issue a CSRF cookie if the browser has none (the middleware normally does).
  const existing = readCookie(request.headers.get("cookie"), CSRF_COOKIE);
  return json(204, null, existing ? [] : [csrfCookieHeader(newCsrfToken())]);
}

export async function POST(request: NextRequest, context: RouteContext): Promise<Response> {
  const { action } = await context.params;
  const spec = ACTIONS[action];
  if (!spec) return error(404, "NOT_FOUND", "Unknown authentication action.");

  if (!sameOriginRequest(request)) {
    return error(403, "CROSS_ORIGIN_REQUEST", "Cross-origin requests are not allowed.");
  }
  if (!csrfValid(request)) {
    return error(
      403,
      "CSRF_TOKEN_INVALID",
      "Your security token is missing or expired. Reload the page and try again.",
    );
  }

  const config = backendConfig();
  if (config.isProduction && !config.apiKey) {
    reportMissingBackendConfig("SOULY_API_KEY");
    return error(503, "BACKEND_NOT_CONFIGURED", "The backend API key is not configured on this server.");
  }
  if (!config.backendUrl.trim()) {
    reportMissingBackendConfig("SOULY_BACKEND_URL");
    return error(503, "BACKEND_NOT_CONFIGURED", "The backend URL is not configured on this server.");
  }

  const payload = await readPayload(request, spec.fields);
  if (payload === null) return error(400, "INVALID_REQUEST", "The request body is not valid.");
  const clientIp = clientAddress(request);

  if (action === "logout") {
    const refresh = readCookie(request.headers.get("cookie"), REFRESH_COOKIE);
    if (refresh) {
      try {
        await postBackendAuth(spec.path, { refresh_token: refresh }, config, clientIp);
      } catch {
        // Cookies are cleared regardless; an unreachable backend cannot keep
        // this browser signed in.
      }
    }
    return json(204, null, [
      ...clearSessionCookieHeaders(),
      `${WORKSPACE_COOKIE}=; Path=/; Max-Age=0; SameSite=Lax`,
    ]);
  }

  let result: BackendJson;
  try {
    result = await postBackendAuth(spec.path, payload, config, clientIp);
  } catch {
    return error(502, "BACKEND_UNREACHABLE", "The Souly backend is unreachable.");
  }

  if (action === "login" || action === "register") {
    if ((result.status === 200 || result.status === 201) && isSession(result.body)) {
      // Fresh CSRF token at sign-in so a token planted before login is useless.
      return json(result.status, { user: result.body.user }, [
        ...sessionCookieHeaders(result.body),
        csrfCookieHeader(newCsrfToken()),
      ]);
    }
    if (action === "register" && result.status === 202) {
      const pending = result.body as { status?: unknown; email?: unknown } | null;
      return json(202, {
        status: "verification_required",
        email: typeof pending?.email === "string" ? pending.email : null,
      });
    }
    return relayError(result);
  }

  if (result.status >= 400) return relayError(result);

  if (action === "reset-password") {
    // The backend revoked every session for the account; drop this browser's.
    return json(200, { status: "ok" }, clearSessionCookieHeaders());
  }
  return json(result.status === 202 ? 202 : 200, { status: "ok" });
}
