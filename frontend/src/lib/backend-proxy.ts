/**
 * Server-only proxy between the browser and the Souly backend.
 *
 * The shared backend API key must NEVER be shipped to the browser. The client
 * calls same-origin `/api/backend/*`; this module (used only from a Next.js
 * route handler) forwards the request and adds the key server-side.
 *
 * User identity is supplied by the Next.js session layer: the route handler
 * reads the Souly-issued access token from its HttpOnly cookie and passes it
 * with the selected workspace id. The browser cannot choose either credential:
 * any Authorization header it sends is dropped here, and no third-party
 * identity token is ever forwarded.
 */

import { GUEST_COOKIE } from "@/lib/auth-cookies";
import { DEFAULT_REQUEST_TIMEOUT_MS } from "@/lib/auth-session";
import { reportMissingBackendConfig } from "@/lib/config-diagnostics";

export interface BackendProxyConfig {
  backendUrl: string;
  apiKey: string;
  maxBodyBytes: number;
  isProduction: boolean;
  /** Bounded upstream wait; a hung backend becomes a 504, never a hung socket. */
  requestTimeoutMs?: number;
  accessToken?: string;
  workspaceId?: string;
  /** Guest cookie to forward. The browser's other cookies never leave this host. */
  guestCookie?: string;
  /** A Souly session existed but could not be read or renewed. */
  authError?: boolean;
  /** Browser address for backend auth rate limiting (trusted only behind the BFF). */
  clientIp?: string;
}

const ALLOWED_METHODS = new Set(["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"]);

const FORWARDED_RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "content-length",
  "etag",
  "last-modified",
];

export { GUEST_COOKIE };

/** Extracts only the guest cookie; Souly session cookies stay on this host. */
export function guestCookieFrom(header: string | null): string | undefined {
  if (!header) return undefined;
  for (const part of header.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(`${GUEST_COOKIE}=`)) return trimmed;
  }
  return undefined;
}

function errorResponse(status: number, code: string, message: string): Response {
  return new Response(JSON.stringify({ error: { code, message } }), {
    status,
    headers: {
      "content-type": "application/json",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
    },
  });
}

/** Rejects empty/dot/separator segments so the proxy cannot escape its prefix. */
export function sanitizeProxyPath(path: string[]): string[] | null {
  if (!Array.isArray(path) || path.length === 0) return null;
  const safe: string[] = [];
  for (const segment of path) {
    if (
      typeof segment !== "string" ||
      segment.length === 0 ||
      segment === "." ||
      segment === ".." ||
      segment.includes("/") ||
      segment.includes("\\")
    ) {
      return null;
    }
    safe.push(segment);
  }
  return safe;
}

export async function proxyBackendRequest(
  request: Request,
  path: string[],
  config: BackendProxyConfig,
  fetchImpl: typeof fetch = fetch,
): Promise<Response> {
  const method = request.method.toUpperCase();
  if (!ALLOWED_METHODS.has(method)) {
    return errorResponse(405, "METHOD_NOT_ALLOWED", "This method is not proxied.");
  }

  // Fail closed rather than calling an open backend from a production frontend.
  if (config.isProduction && !config.apiKey) {
    reportMissingBackendConfig("SOULY_API_KEY");
    return errorResponse(
      503,
      "BACKEND_NOT_CONFIGURED",
      "The backend API key is not configured on this server.",
    );
  }

  // Never silently fall back to a loopback backend in production. A missing
  // URL is a deployment configuration error and must be visible as such.
  if (!config.backendUrl.trim()) {
    reportMissingBackendConfig("SOULY_BACKEND_URL");
    return errorResponse(
      503,
      "BACKEND_NOT_CONFIGURED",
      "The backend URL is not configured on this server.",
    );
  }

  const safePath = sanitizeProxyPath(path);
  if (!safePath) {
    return errorResponse(400, "INVALID_PROXY_PATH", "The requested API path is not valid.");
  }

  const requestUrl = new URL(request.url);
  if (method !== "GET" && method !== "HEAD") {
    const origin = request.headers.get("origin");
    // Compare against the Host the browser actually used, not request.url:
    // Next.js can canonicalize its internal request URL (for example
    // 127.0.0.1 -> localhost), which would otherwise reject a genuine
    // same-origin mutation from a non-canonical host such as a LAN address.
    const requestHost =
      request.headers.get("x-forwarded-host") ??
      request.headers.get("host") ??
      requestUrl.host;
    if (origin) {
      let originHost: string;
      try {
        originHost = new URL(origin).host;
      } catch {
        return errorResponse(403, "CROSS_ORIGIN_REQUEST", "Cross-origin mutations are not allowed.");
      }
      if (originHost !== requestHost) {
        return errorResponse(403, "CROSS_ORIGIN_REQUEST", "Cross-origin mutations are not allowed.");
      }
    }
  }

  const upstream = new URL(
    `${config.backendUrl.replace(/\/+$/, "")}/${safePath.map(encodeURIComponent).join("/")}`,
  );
  upstream.search = requestUrl.search;

  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  headers.set("accept", request.headers.get("accept") ?? "application/json");
  // The browser's own X-API-Key and Authorization are ignored; only values
  // derived server-side from the session are forwarded.
  if (config.apiKey) headers.set("x-api-key", config.apiKey);
  if (config.accessToken) headers.set("authorization", `Bearer ${config.accessToken}`);
  if (config.workspaceId) headers.set("x-workspace-id", config.workspaceId);
  if (config.guestCookie) headers.set("cookie", config.guestCookie);
  if (config.clientIp) headers.set("x-forwarded-for", config.clientIp);
  // A session that existed but could not be read must fail closed on the
  // backend: it may never be silently downgraded to a guest session.
  if (config.authError) headers.set("x-souly-auth-error", "1");

  let body: ArrayBuffer | undefined;
  if (method !== "GET" && method !== "HEAD") {
    body = await request.arrayBuffer();
    if (body.byteLength > config.maxBodyBytes) {
      return errorResponse(
        413,
        "REQUEST_TOO_LARGE",
        "The request body is larger than this server accepts.",
      );
    }
  }

  let response: Response;
  try {
    response = await fetchImpl(upstream.toString(), {
      method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(config.requestTimeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS),
    });
  } catch (error) {
    // A timeout is distinct from an unreachable backend: both are bounded
    // failures, but only one means the request may succeed if retried.
    const name = (error as { name?: unknown } | null)?.name;
    if (name === "TimeoutError" || name === "AbortError") {
      return errorResponse(
        504,
        "BACKEND_TIMEOUT",
        "The Souly backend took too long to respond.",
      );
    }
    return errorResponse(502, "BACKEND_UNREACHABLE", "The Souly backend is unreachable.");
  }

  const responseHeaders = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const value = response.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  // Guest session cookie: HttpOnly, SameSite=Lax, no Max-Age/Expires. Passing
  // it through the same-origin proxy is what makes the browser store it for
  // the frontend origin without JavaScript ever seeing the token.
  const setCookies =
    (response.headers as Headers & { getSetCookie?: () => string[] }).getSetCookie?.() ?? [];
  for (const cookie of setCookies) {
    if (cookie.startsWith(`${GUEST_COOKIE}=`)) responseHeaders.append("set-cookie", cookie);
  }
  responseHeaders.set("cache-control", "no-store");
  responseHeaders.set("x-content-type-options", "nosniff");

  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers: responseHeaders,
  });
}
