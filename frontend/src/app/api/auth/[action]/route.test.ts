import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const fetchMock = vi.fn();
const CSRF = "e".repeat(64);

function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

const SESSION = {
  access_token: "header.payload.signature",
  refresh_token: "refresh-secret-value-0123456789",
  token_type: "bearer",
  expires_in: 900,
  refresh_expires_in: 2592000,
  user: { authenticated: true, email: "ada@example.com", workspaces: [] },
};

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("SOULY_BACKEND_URL", "http://backend.test");
  vi.stubEnv("SOULY_API_KEY", "server-side-key");
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function post(action: string, body: unknown, headers: Record<string, string> = {}) {
  return new NextRequest(`http://localhost:3000/api/auth/${action}`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      host: "localhost:3000",
      origin: "http://localhost:3000",
      cookie: `souly_csrf=${CSRF}`,
      "x-csrf-token": CSRF,
      ...headers,
    },
    body: JSON.stringify(body),
  });
}

function ctx(action: string) {
  return { params: Promise.resolve({ action }) };
}

function cookiesOf(response: Response): string[] {
  return (response.headers as Headers & { getSetCookie: () => string[] }).getSetCookie();
}

describe("POST /api/auth/login", () => {
  it("stores tokens only in HttpOnly cookies and never returns them", async () => {
    fetchMock.mockResolvedValue(json(200, SESSION));
    const { POST } = await import("./route");
    const response = await POST(
      post("login", { email: "ada@example.com", password: "pw", extra: "dropped" }, { "x-forwarded-for": "203.0.113.9" }),
      ctx("login"),
    );

    expect(response.status).toBe(200);
    const text = await response.text();
    expect(text).not.toContain(SESSION.access_token);
    expect(text).not.toContain(SESSION.refresh_token);
    expect(JSON.parse(text)).toEqual({ user: SESSION.user });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://backend.test/auth/login");
    expect(JSON.parse(init.body)).toEqual({ email: "ada@example.com", password: "pw" });
    expect(init.headers.get("x-api-key")).toBe("server-side-key");
    expect(init.headers.get("x-forwarded-for")).toBe("203.0.113.9");

    const cookies = cookiesOf(response);
    const access = cookies.find((c) => c.startsWith("souly_access="))!;
    const refresh = cookies.find((c) => c.startsWith("souly_refresh="))!;
    expect(access).toMatch(/HttpOnly/);
    expect(access).toMatch(/SameSite=Lax/);
    expect(access).toMatch(/Max-Age=900/);
    expect(refresh).toMatch(/HttpOnly/);
    expect(refresh).toMatch(/Max-Age=2592000/);
    // CSRF token rotates at sign-in and is readable by page script by design.
    const csrf = cookies.find((c) => c.startsWith("souly_csrf="))!;
    expect(csrf).not.toMatch(/HttpOnly/);
    expect(csrf).not.toContain(CSRF);
  });

  it("marks cookies Secure in production", async () => {
    vi.stubEnv("NODE_ENV", "production");
    fetchMock.mockResolvedValue(json(200, SESSION));
    const { POST } = await import("./route");
    const response = await POST(post("login", { email: "a@b.co", password: "pw" }), ctx("login"));
    for (const cookie of cookiesOf(response)) expect(cookie).toMatch(/; Secure/);
  });

  it("relays the backend's safe error and Retry-After", async () => {
    fetchMock.mockResolvedValue(
      json(429, { error: { code: "AUTH_RATE_LIMITED", message: "Too many attempts." } }, { "retry-after": "42" }),
    );
    const { POST } = await import("./route");
    const response = await POST(post("login", { email: "a@b.co", password: "pw" }), ctx("login"));
    expect(response.status).toBe(429);
    expect(response.headers.get("retry-after")).toBe("42");
    expect((await response.json()).error.code).toBe("AUTH_RATE_LIMITED");
    expect(cookiesOf(response)).toEqual([]);
  });

  it("rejects requests without a matching CSRF token", async () => {
    const { POST } = await import("./route");
    const response = await POST(
      post("login", { email: "a@b.co", password: "pw" }, { "x-csrf-token": "" }),
      ctx("login"),
    );
    expect(response.status).toBe(403);
    expect((await response.json()).error.code).toBe("CSRF_TOKEN_INVALID");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("rejects cross-origin requests", async () => {
    const { POST } = await import("./route");
    const response = await POST(
      post("login", { email: "a@b.co", password: "pw" }, { origin: "https://evil.example" }),
      ctx("login"),
    );
    expect(response.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("fails closed in production without a backend API key", async () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("SOULY_API_KEY", "");
    const { POST } = await import("./route");
    const response = await POST(post("login", { email: "a@b.co", password: "pw" }), ctx("login"));
    expect(response.status).toBe(503);
  });
});

describe("production configuration errors", () => {
  it("reports a missing backend URL clearly and logs only the variable name", async () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("SOULY_BACKEND_URL", "");
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    const { POST } = await import("./route");
    const response = await POST(post("login", { email: "a@b.co", password: "pw" }), ctx("login"));
    expect(response.status).toBe(503);
    const body = await response.json();
    expect(body.error.code).toBe("BACKEND_NOT_CONFIGURED");
    expect(fetchMock).not.toHaveBeenCalled();
    const logged = log.mock.calls.flat().join(" ");
    expect(logged).toContain("SOULY_BACKEND_URL");
    expect(logged).not.toContain("server-side-key");
    log.mockRestore();
  });

  it("reports a missing API key by name without printing any secret", async () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("SOULY_API_KEY", "");
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    const { POST } = await import("./route");
    const response = await POST(post("login", { email: "a@b.co", password: "pw" }), ctx("login"));
    expect((await response.json()).error.code).toBe("BACKEND_NOT_CONFIGURED");
    expect(log.mock.calls.flat().join(" ")).toContain("SOULY_API_KEY");
    log.mockRestore();
  });
});

describe("POST /api/auth/register", () => {
  it("signs the new user in with cookies", async () => {
    fetchMock.mockResolvedValue(json(201, SESSION));
    const { POST } = await import("./route");
    const response = await POST(
      post("register", { email: "ada@example.com", password: "long enough pw", display_name: "Ada" }),
      ctx("register"),
    );
    expect(response.status).toBe(201);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      email: "ada@example.com",
      password: "long enough pw",
      display_name: "Ada",
    });
    expect(cookiesOf(response).some((c) => c.startsWith("souly_refresh="))).toBe(true);
  });

  it("returns a pending state without cookies when verification is required", async () => {
    fetchMock.mockResolvedValue(json(202, { status: "verification_required", email: "ada@example.com" }));
    const { POST } = await import("./route");
    const response = await POST(post("register", { email: "ada@example.com", password: "long enough pw" }), ctx("register"));
    expect(response.status).toBe(202);
    expect(await response.json()).toEqual({ status: "verification_required", email: "ada@example.com" });
    expect(cookiesOf(response)).toEqual([]);
  });

  it("rejects non-string fields", async () => {
    const { POST } = await import("./route");
    const response = await POST(post("register", { email: ["x"], password: "pw" }), ctx("register"));
    expect(response.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("POST /api/auth/logout", () => {
  it("revokes the session server-side and clears every session cookie", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    const { POST } = await import("./route");
    const response = await POST(
      post("logout", {}, { cookie: `souly_csrf=${CSRF}; souly_access=a.b.c; souly_refresh=refresh-1` }),
      ctx("logout"),
    );
    expect(response.status).toBe(204);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://backend.test/auth/logout");
    expect(JSON.parse(init.body)).toEqual({ refresh_token: "refresh-1" });
    const cookies = cookiesOf(response);
    for (const name of ["souly_access", "souly_refresh", "souly_workspace_id"]) {
      expect(cookies.some((c) => c.startsWith(`${name}=;`) && /Max-Age=0/.test(c))).toBe(true);
    }
  });

  it("still clears cookies when the backend is unreachable", async () => {
    fetchMock.mockRejectedValue(new TypeError("down"));
    const { POST } = await import("./route");
    const response = await POST(
      post("logout", {}, { cookie: `souly_csrf=${CSRF}; souly_refresh=refresh-1` }),
      ctx("logout"),
    );
    expect(response.status).toBe(204);
    expect(cookiesOf(response).some((c) => c.startsWith("souly_refresh=;"))).toBe(true);
  });
});

describe("password reset and verification", () => {
  it("forwards only the reset token and new password, then clears the session", async () => {
    fetchMock.mockResolvedValue(json(200, { status: "ok" }));
    const { POST } = await import("./route");
    const response = await POST(
      post("reset-password", { token: "t".repeat(40), new_password: "a new long password", email: "x@y.z" }),
      ctx("reset-password"),
    );
    expect(response.status).toBe(200);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      token: "t".repeat(40),
      new_password: "a new long password",
    });
    expect(cookiesOf(response).some((c) => c.startsWith("souly_refresh=;"))).toBe(true);
  });

  it("relays an invalid reset link", async () => {
    fetchMock.mockResolvedValue(json(400, { error: { code: "INVALID_RESET_TOKEN", message: "expired" } }));
    const { POST } = await import("./route");
    const response = await POST(
      post("reset-password", { token: "t".repeat(40), new_password: "a new long password" }),
      ctx("reset-password"),
    );
    expect(response.status).toBe(400);
    expect((await response.json()).error.code).toBe("INVALID_RESET_TOKEN");
  });

  it("forwards forgot-password and verify-email", async () => {
    fetchMock.mockResolvedValueOnce(json(202, { status: "ok" }));
    fetchMock.mockResolvedValueOnce(json(200, { status: "ok" }));
    const { POST } = await import("./route");
    expect((await POST(post("forgot-password", { email: "a@b.co" }), ctx("forgot-password"))).status).toBe(202);
    expect((await POST(post("verify-email", { token: "v".repeat(40) }), ctx("verify-email"))).status).toBe(200);
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
      "http://backend.test/auth/forgot-password",
      "http://backend.test/auth/verify-email",
    ]);
  });

  it("rejects unknown actions", async () => {
    const { POST } = await import("./route");
    const response = await POST(post("refresh", {}), ctx("refresh"));
    expect(response.status).toBe(404);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("GET /api/auth/csrf", () => {
  it("issues a CSRF cookie only when missing", async () => {
    const { GET } = await import("./route");
    const fresh = await GET(new NextRequest("http://localhost:3000/api/auth/csrf"), ctx("csrf"));
    expect(fresh.status).toBe(204);
    expect(cookiesOf(fresh)[0]).toMatch(/^souly_csrf=[0-9a-f]{64};/);

    const existing = await GET(
      new NextRequest("http://localhost:3000/api/auth/csrf", { headers: { cookie: `souly_csrf=${CSRF}` } }),
      ctx("csrf"),
    );
    expect(cookiesOf(existing)).toEqual([]);
  });
});
