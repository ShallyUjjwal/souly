import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  guestCookieFrom,
  proxyBackendRequest,
  sanitizeProxyPath,
  type BackendProxyConfig,
} from "@/lib/backend-proxy";

const fetchMock = vi.fn();

function config(overrides: Partial<BackendProxyConfig> = {}): BackendProxyConfig {
  return {
    backendUrl: "http://127.0.0.1:8000",
    apiKey: "server-only-key",
    maxBodyBytes: 1024,
    isProduction: false,
    ...overrides,
  };
}

function upstream(body: unknown = { ok: true }, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

beforeEach(() => {
  fetchMock.mockReset();
});

describe("backend proxy path validation", () => {
  it("rejects dot, empty and separator segments", () => {
    expect(sanitizeProxyPath([])).toBeNull();
    expect(sanitizeProxyPath([".."])).toBeNull();
    expect(sanitizeProxyPath(["."])).toBeNull();
    expect(sanitizeProxyPath(["reports/../datasets"])).toBeNull();
    expect(sanitizeProxyPath(["reports", "..", "datasets"])).toBeNull();
    expect(sanitizeProxyPath(["datasets"])).toEqual(["datasets"]);
  });

  it("returns 400 without calling the backend for invalid paths", async () => {
    const response = await proxyBackendRequest(
      new Request("http://localhost:3000/api/backend/..%2Fsecrets"),
      ["..", "secrets"],
      config(),
      fetchMock,
    );

    expect(response.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("backend proxy forwarding", () => {
  it("forwards same-origin GETs and injects only the server key", async () => {
    fetchMock.mockResolvedValue(upstream({ datasets: [] }));
    const request = new Request("http://localhost:3000/api/backend/datasets?limit=5", {
      headers: { "x-api-key": "attacker-supplied" },
    });

    const response = await proxyBackendRequest(request, ["datasets"], config(), fetchMock);

    expect(response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:8000/datasets?limit=5");
    expect(init.method).toBe("GET");
    expect(init.headers.get("x-api-key")).toBe("server-only-key");
    expect(init.headers.get("authorization")).toBeNull();
    expect(response.headers.get("cache-control")).toBe("no-store");
  });

  it("forwards the verified session and workspace, never browser credentials", async () => {
    fetchMock.mockResolvedValue(upstream({ datasets: [] }));
    const request = new Request("http://localhost:3000/api/backend/datasets", {
      headers: {
        authorization: "Bearer attacker-token",
        "x-workspace-id": "attacker-workspace",
        "x-api-key": "attacker-key",
      },
    });

    await proxyBackendRequest(
      request,
      ["datasets"],
      config({ accessToken: "verified-session", workspaceId: "verified-workspace" }),
      fetchMock,
    );

    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers.get("authorization")).toBe("Bearer verified-session");
    expect(init.headers.get("x-workspace-id")).toBe("verified-workspace");
    expect(init.headers.get("x-api-key")).toBe("server-only-key");
  });

  it("forwards binary download headers from the backend", async () => {
    fetchMock.mockResolvedValue(
      new Response("pdf-bytes", {
        status: 200,
        headers: {
          "content-type": "application/pdf",
          "content-disposition": 'attachment; filename="report.pdf"',
        },
      }),
    );

    const response = await proxyBackendRequest(
      new Request("http://localhost:3000/api/backend/reports/r1/exports/e1"),
      ["reports", "r1", "exports", "e1"],
      config(),
      fetchMock,
    );

    expect(response.status).toBe(200);
    expect(response.headers.get("content-type")).toBe("application/pdf");
    expect(response.headers.get("content-disposition")).toContain("report.pdf");
    expect(response.headers.get("x-content-type-options")).toBe("nosniff");
  });

  it("blocks cross-origin mutations", async () => {
    const request = new Request("http://localhost:3000/api/backend/datasets", {
      method: "POST",
      headers: { origin: "https://evil.example", "content-type": "application/json" },
      body: "{}",
    });

    const response = await proxyBackendRequest(request, ["datasets"], config(), fetchMock);

    expect(response.status).toBe(403);
    await expect(response.json()).resolves.toMatchObject({
      error: { code: "CROSS_ORIGIN_REQUEST" },
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("allows same-origin mutations", async () => {
    fetchMock.mockResolvedValue(upstream({ id: "ds-1" }, 201));
    const request = new Request("http://localhost:3000/api/backend/datasets/upload", {
      method: "POST",
      headers: { origin: "http://localhost:3000", "content-type": "text/csv" },
      body: "a,b\n1,2\n",
    });

    const response = await proxyBackendRequest(request, ["datasets", "upload"], config(), fetchMock);

    expect(response.status).toBe(201);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("accepts a same-origin mutation when the runtime canonicalizes the URL host", async () => {
    fetchMock.mockResolvedValue(upstream({ anomalies: [] }));
    // Next.js may hand the route handler a localhost URL for a request the
    // browser made to 127.0.0.1; the Host header is the browser's real origin.
    const request = new Request("http://localhost:3000/api/backend/datasets/ds-1/anomalies", {
      method: "POST",
      headers: {
        origin: "http://127.0.0.1:3000",
        host: "127.0.0.1:3000",
        "content-type": "application/json",
      },
      body: "{}",
    });

    const response = await proxyBackendRequest(
      request,
      ["datasets", "ds-1", "anomalies"],
      config(),
      fetchMock,
    );

    expect(response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("rejects bodies over the proxy limit", async () => {
    const request = new Request("http://localhost:3000/api/backend/datasets", {
      method: "POST",
      headers: { origin: "http://localhost:3000", "content-type": "application/json" },
      body: "x".repeat(2048),
    });

    const response = await proxyBackendRequest(request, ["datasets"], config(), fetchMock);

    expect(response.status).toBe(413);
    await expect(response.json()).resolves.toMatchObject({
      error: { code: "REQUEST_TOO_LARGE" },
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("bounds every upstream call with a timeout signal", async () => {
    fetchMock.mockResolvedValue(upstream({ datasets: [] }));

    await proxyBackendRequest(
      new Request("http://localhost:3000/api/backend/datasets"),
      ["datasets"],
      config({ requestTimeoutMs: 1234 }),
      fetchMock,
    );

    const [, init] = fetchMock.mock.calls[0];
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  it("maps an upstream timeout to a bounded 504", async () => {
    fetchMock.mockRejectedValue(
      Object.assign(new Error("The operation was aborted"), { name: "TimeoutError" }),
    );

    const response = await proxyBackendRequest(
      new Request("http://localhost:3000/api/backend/datasets"),
      ["datasets"],
      config(),
      fetchMock,
    );

    expect(response.status).toBe(504);
    await expect(response.json()).resolves.toMatchObject({ error: { code: "BACKEND_TIMEOUT" } });
  });

  it("maps an unreachable backend to a safe 502", async () => {
    fetchMock.mockRejectedValue(new TypeError("ECONNREFUSED 127.0.0.1:8000"));

    const response = await proxyBackendRequest(
      new Request("http://localhost:3000/api/backend/datasets"),
      ["datasets"],
      config(),
      fetchMock,
    );

    expect(response.status).toBe(502);
    const text = await response.text();
    expect(text).not.toContain("ECONNREFUSED");
    expect(JSON.parse(text).error.code).toBe("BACKEND_UNREACHABLE");
  });
  it("fails closed in production when the server key is missing", async () => {
    const response = await proxyBackendRequest(
      new Request("http://localhost:3000/api/backend/datasets"),
      ["datasets"],
      config({ isProduction: true, apiKey: "" }),
      fetchMock,
    );

    expect(response.status).toBe(503);
    await expect(response.json()).resolves.toMatchObject({
      error: { code: "BACKEND_NOT_CONFIGURED" },
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("fails closed in production when the backend URL is missing", async () => {
    const response = await proxyBackendRequest(
      new Request("http://localhost:3000/api/backend/datasets"),
      ["datasets"],
      config({ isProduction: true, backendUrl: "" }),
      fetchMock,
    );

    expect(response.status).toBe(503);
    await expect(response.json()).resolves.toMatchObject({
      error: { code: "BACKEND_NOT_CONFIGURED" },
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("backend proxy guest session", () => {
  it("forwards only the guest cookie, never the sign-in cookies", async () => {
    fetchMock.mockResolvedValue(upstream({ datasets: [] }));
    const cookieHeader = "sb-access-token=secret; souly_guest=guest-token; sb-refresh-token=secret";

    await proxyBackendRequest(
      new Request("http://localhost:3000/api/backend/datasets", { headers: { cookie: cookieHeader } }),
      ["datasets"],
      config({ guestCookie: guestCookieFrom(cookieHeader) }),
      fetchMock,
    );

    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers.get("cookie")).toBe("souly_guest=guest-token");
  });

  it("returns the guest cookie to the browser and nothing else", async () => {
    fetchMock.mockResolvedValue(
      upstream({ id: "guest-session" }, 201, {
        "set-cookie": "souly_guest=new-token; HttpOnly; Path=/",
      }),
    );

    const response = await proxyBackendRequest(
      new Request("http://localhost:3000/api/backend/guest/session", {
        method: "POST",
        headers: { origin: "http://localhost:3000", "content-type": "application/json" },
        body: "{}",
      }),
      ["guest", "session"],
      config(),
      fetchMock,
    );

    const cookies = response.headers.getSetCookie();
    expect(cookies).toHaveLength(1);
    expect(cookies[0]).toContain("souly_guest=new-token");
    expect(cookies[0]).toContain("HttpOnly");
  });
});
