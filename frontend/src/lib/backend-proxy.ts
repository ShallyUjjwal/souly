/**
 * Server-only proxy between the browser and the Souly backend.
 *
 * The shared backend API key must NEVER be shipped to the browser. The client
 * calls same-origin `/api/backend/*`; this module (used only from a Next.js
 * route handler) forwards the request and adds the key server-side.
 *
 * User identity is supplied by the Next.js session layer: the route handler
 * passes the verified Supabase access token and the selected workspace id.
 * The browser cannot choose either credential — any Authorization header it
 * sends is dropped here.
 */

export interface BackendProxyConfig {
  backendUrl: string;
  apiKey: string;
  maxBodyBytes: number;
  isProduction: boolean;
  accessToken?: string;
  workspaceId?: string;
}

const ALLOWED_METHODS = new Set(["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"]);

const FORWARDED_RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "content-length",
  "etag",
  "last-modified",
];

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
    return errorResponse(
      503,
      "BACKEND_NOT_CONFIGURED",
      "The backend API key is not configured on this server.",
    );
  }

  const safePath = sanitizeProxyPath(path);
  if (!safePath) {
    return errorResponse(400, "INVALID_PROXY_PATH", "The requested API path is not valid.");
  }

  const requestUrl = new URL(request.url);
  if (method !== "GET" && method !== "HEAD") {
    const origin = request.headers.get("origin");
    if (origin && origin !== requestUrl.origin) {
      return errorResponse(403, "CROSS_ORIGIN_REQUEST", "Cross-origin mutations are not allowed.");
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
    });
  } catch {
    return errorResponse(502, "BACKEND_UNREACHABLE", "The Souly backend is unreachable.");
  }

  const responseHeaders = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const value = response.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  responseHeaders.set("cache-control", "no-store");
  responseHeaders.set("x-content-type-options", "nosniff");

  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers: responseHeaders,
  });
}
