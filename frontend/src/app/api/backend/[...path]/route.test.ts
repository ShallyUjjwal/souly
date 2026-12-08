import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  proxyBackendRequest: vi.fn(),
  fetch: vi.fn(),
}));

vi.mock("@/lib/backend-proxy", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/backend-proxy")>();
  return { ...actual, proxyBackendRequest: mocks.proxyBackendRequest };
});

const CSRF = "a".repeat(64);

function jwt(expSecondsFromNow: number): string {
  const enc = (value: object) =>
    Buffer.from(JSON.stringify(value)).toString("base64url");
  const exp = Math.floor(Date.now() / 1000) + expSecondsFromNow;
  return `${enc({ alg: "HS256", typ: "JWT" })}.${enc({ sub: "u", sid: "s", typ: "access", exp })}.sig`;
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

beforeEach(async () => {
  vi.resetModules();
  vi.stubEnv("SOULY_GUEST_ACCESS", "true");
  vi.stubEnv("SOULY_BACKEND_URL", "http://backend.test");
  mocks.proxyBackendRequest.mockReset();
  mocks.proxyBackendRequest.mockImplementation(async () => new Response("ok", { status: 200 }));
  mocks.fetch.mockReset();
  mocks.fetch.mockResolvedValue(
    new Response(null, {
      status: 201,
      headers: { "set-cookie": "souly_guest=guest-1; Path=/; HttpOnly" },
    }),
  );
  vi.stubGlobal("fetch", mocks.fetch);
  const { resetRefreshCoordinator } = await import("@/lib/auth-session");
  resetRefreshCoordinator();
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function request(headers: Record<string, string> = { "x-souly-guest-bootstrap": "tab-bootstrap-key" }, method = "GET", body?: string) {
  return new NextRequest("http://localhost:3000/api/backend/datasets", { headers, method, body });
}

function context(path: string[] = ["datasets"]) {
  return { params: Promise.resolve({ path }) };
}

function setCookies(response: Response): string[] {
  return (response.headers as Headers & { getSetCookie: () => string[] }).getSetCookie();
}

describe("backend proxy guest bootstrap", () => {
  it("creates exactly one guest session for concurrent first-page requests", async () => {
    const { GET } = await import("./route");

    await Promise.all([GET(request(), context()), GET(request(), context())]);

    expect(mocks.fetch).toHaveBeenCalledTimes(1);
    expect(mocks.fetch).toHaveBeenCalledWith(
      "http://backend.test/guest/session",
      expect.objectContaining({ method: "POST" }),
    );
    expect(mocks.proxyBackendRequest).toHaveBeenCalledTimes(2);
  });

  it("does not bootstrap again when the browser already has a guest cookie", async () => {
    const { GET } = await import("./route");
    await GET(
      request({ "x-souly-guest-bootstrap": "tab-bootstrap-key", cookie: "souly_guest=existing" }),
      context(),
    );
    expect(mocks.fetch).not.toHaveBeenCalled();
    expect(mocks.proxyBackendRequest.mock.calls[0][2].guestCookie).toBe("souly_guest=existing");
  });

  it("does not bootstrap for requests without a browser key", async () => {
    const { GET } = await import("./route");
    await GET(new NextRequest("http://localhost:3000/api/backend/datasets"), context());
    expect(mocks.fetch).not.toHaveBeenCalled();
  });

  it("never bootstraps a guest for a browser that holds a Souly session", async () => {
    const { GET } = await import("./route");
    await GET(
      request({
        "x-souly-guest-bootstrap": "tab-bootstrap-key",
        cookie: `souly_access=${jwt(600)}; souly_refresh=r-1`,
      }),
      context(),
    );
    expect(mocks.fetch).not.toHaveBeenCalled();
  });

  it("does not bootstrap when guest access is disabled", async () => {
    vi.stubEnv("SOULY_GUEST_ACCESS", "false");
    const { GET } = await import("./route");
    await GET(request(), context());
    expect(mocks.fetch).not.toHaveBeenCalled();
    expect(mocks.proxyBackendRequest.mock.calls[0][2].guestCookie).toBeUndefined();
  });
});

describe("backend proxy Souly session", () => {
  it("forwards only the Souly access cookie as the bearer token", async () => {
    const { GET } = await import("./route");
    const access = jwt(600);
    await GET(
      request({
        cookie: `souly_access=${access}; souly_refresh=r-1; sb-project-auth-token=foreign`,
        authorization: "Bearer browser-supplied",
        "x-forwarded-for": "198.51.100.7",
      }),
      context(),
    );
    const config = mocks.proxyBackendRequest.mock.calls[0][2];
    expect(config.accessToken).toBe(access);
    expect(config.authError).toBe(false);
    expect(config.clientIp).toBe("198.51.100.7");
    expect(mocks.fetch).not.toHaveBeenCalled();
  });

  it("restores the session by refreshing when the access cookie is missing", async () => {
    const fresh = jwt(900);
    mocks.fetch.mockResolvedValue(
      json(200, { access_token: fresh, refresh_token: "r-2", expires_in: 900, refresh_expires_in: 86400 }),
    );
    const { GET } = await import("./route");
    const response = await GET(request({ cookie: "souly_refresh=r-1" }), context());

    expect(mocks.fetch).toHaveBeenCalledTimes(1);
    const [url, init] = mocks.fetch.mock.calls[0];
    expect(url).toBe("http://backend.test/auth/refresh");
    expect(JSON.parse(init.body)).toEqual({ refresh_token: "r-1" });
    expect(mocks.proxyBackendRequest.mock.calls[0][2].accessToken).toBe(fresh);
    const cookies = setCookies(response);
    expect(cookies.some((c) => c.startsWith(`souly_access=${fresh}`) && /HttpOnly/.test(c))).toBe(true);
    expect(cookies.some((c) => c.startsWith("souly_refresh=r-2") && /HttpOnly/.test(c) && /Max-Age=86400/.test(c))).toBe(true);
  });

  it("refreshes an access token that is about to expire", async () => {
    mocks.fetch.mockResolvedValue(
      json(200, { access_token: jwt(900), refresh_token: "r-2", expires_in: 900 }),
    );
    const { GET } = await import("./route");
    await GET(request({ cookie: `souly_access=${jwt(5)}; souly_refresh=r-1` }), context());
    expect(mocks.fetch).toHaveBeenCalledTimes(1);
  });

  it("shares one refresh rotation between concurrent requests", async () => {
    let release: (value: Response) => void = () => {};
    mocks.fetch.mockImplementation(
      () => new Promise<Response>((resolve) => {
        release = resolve;
      }),
    );
    const { GET } = await import("./route");
    const pending = Promise.all([
      GET(request({ cookie: "souly_refresh=r-1" }), context()),
      GET(request({ cookie: "souly_refresh=r-1" }), context()),
      GET(request({ cookie: "souly_refresh=r-1" }), context()),
    ]);
    await vi.waitFor(() => expect(mocks.fetch).toHaveBeenCalledTimes(1));
    release(json(200, { access_token: jwt(900), refresh_token: "r-2", expires_in: 900 }));
    await pending;
    expect(mocks.fetch).toHaveBeenCalledTimes(1);
    expect(mocks.proxyBackendRequest).toHaveBeenCalledTimes(3);
  });

  it("fails closed and clears cookies when the refresh token is rejected", async () => {
    mocks.fetch.mockResolvedValue(
      json(401, { error: { code: "REFRESH_TOKEN_REUSED", message: "no" } }),
    );
    const { GET } = await import("./route");
    const response = await GET(
      request({ cookie: "souly_refresh=r-old", "x-souly-guest-bootstrap": "tab-bootstrap-key" }),
      context(),
    );
    const config = mocks.proxyBackendRequest.mock.calls[0][2];
    expect(config.accessToken).toBeUndefined();
    expect(config.authError).toBe(true);
    // A dead session is never silently downgraded to a guest.
    expect(config.guestCookie).toBeUndefined();
    const cookies = setCookies(response);
    expect(cookies.some((c) => c.startsWith("souly_access=;") && /Max-Age=0/.test(c))).toBe(true);
    expect(cookies.some((c) => c.startsWith("souly_refresh=;") && /Max-Age=0/.test(c))).toBe(true);
  });

  it("refreshes once and replays the request after an expired-token 401", async () => {
    const access = jwt(600);
    const renewed = jwt(900);
    mocks.proxyBackendRequest
      .mockImplementationOnce(async () => json(401, { error: { code: "TOKEN_EXPIRED", message: "expired" } }))
      .mockImplementationOnce(async (req: Request) => new Response(await req.text(), { status: 200 }));
    mocks.fetch.mockResolvedValue(json(200, { access_token: renewed, refresh_token: "r-2", expires_in: 900 }));
    const { POST } = await import("./route");
    const response = await POST(
      request(
        { cookie: `souly_access=${access}; souly_refresh=r-1; souly_csrf=${CSRF}`, "x-csrf-token": CSRF, "content-type": "application/json" },
        "POST",
        JSON.stringify({ name: "Q1" }),
      ),
      context(),
    );
    expect(mocks.proxyBackendRequest).toHaveBeenCalledTimes(2);
    expect(mocks.proxyBackendRequest.mock.calls[1][2].accessToken).toBe(renewed);
    expect(await response.text()).toBe(JSON.stringify({ name: "Q1" }));
    expect(setCookies(response).some((c) => c.startsWith(`souly_access=${renewed}`))).toBe(true);
  });
});

describe("backend proxy CSRF", () => {
  it("rejects a mutation without the double-submit token", async () => {
    const { POST } = await import("./route");
    const response = await POST(
      request({ cookie: `souly_access=${jwt(600)}; souly_csrf=${CSRF}` }, "POST", "{}"),
      context(),
    );
    expect(response.status).toBe(403);
    expect((await response.json()).error.code).toBe("CSRF_TOKEN_INVALID");
    expect(mocks.proxyBackendRequest).not.toHaveBeenCalled();
  });

  it("rejects a header that does not match the cookie", async () => {
    const { DELETE } = await import("./route");
    const response = await DELETE(
      request({ cookie: `souly_csrf=${CSRF}`, "x-csrf-token": "b".repeat(64) }, "DELETE"),
      context(),
    );
    expect(response.status).toBe(403);
  });

  it("lets a matching token through", async () => {
    const { POST } = await import("./route");
    const response = await POST(
      request({ cookie: `souly_access=${jwt(600)}; souly_csrf=${CSRF}`, "x-csrf-token": CSRF }, "POST", "{}"),
      context(),
    );
    expect(response.status).toBe(200);
    expect(mocks.proxyBackendRequest).toHaveBeenCalledTimes(1);
  });

  it("does not require a token for reads", async () => {
    const { GET } = await import("./route");
    const response = await GET(request({}), context());
    expect(response.status).toBe(200);
  });
});
