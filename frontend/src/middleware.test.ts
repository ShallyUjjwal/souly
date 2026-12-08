import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("SOULY_GUEST_ACCESS", "false");
});

afterEach(() => {
  vi.unstubAllEnvs();
});

function req(path: string, cookie = "") {
  return new NextRequest(`http://localhost:3000${path}`, cookie ? { headers: { cookie } } : undefined);
}

async function run(path: string, cookie = "") {
  const { middleware } = await import("./middleware");
  return middleware(req(path, cookie));
}

describe("protected routes", () => {
  it("sends signed-out visitors to /login and keeps where they were going", async () => {
    const response = await run("/reports/r1?tab=blocks");
    expect(response.status).toBe(307);
    const location = new URL(response.headers.get("location")!);
    expect(location.pathname).toBe("/login");
    expect(location.searchParams.get("next")).toBe("/reports/r1?tab=blocks");
  });

  it("lets a browser with a Souly session through", async () => {
    expect((await run("/datasets", "souly_access=a.b.c")).headers.get("location")).toBeNull();
    // An expired access cookie is gone, but the refresh cookie restores the session.
    expect((await run("/datasets", "souly_refresh=r-1")).headers.get("location")).toBeNull();
  });

  it("ignores foreign identity cookies", async () => {
    const response = await run("/datasets", "sb-project-auth-token=whatever");
    expect(response.status).toBe(307);
  });

  it("lets guests through when guest access is enabled", async () => {
    vi.stubEnv("SOULY_GUEST_ACCESS", "true");
    const response = await run("/datasets");
    expect(response.headers.get("location")).toBeNull();
  });

  it("keeps public pages and API routes reachable", async () => {
    for (const path of [
      "/login",
      "/register",
      "/forgot-password",
      "/reset-password?token=x",
      "/verify-email?token=x",
      "/reports/shared/abc",
      "/api/backend/datasets",
      "/api/auth/csrf",
    ]) {
      expect((await run(path)).headers.get("location"), path).toBeNull();
    }
  });
});

describe("landing page", () => {
  for (const guest of ["false", "true"]) {
    it(`shows the welcome page, not sign-in, to a first-time visitor (guest access ${guest})`, async () => {
      vi.stubEnv("SOULY_GUEST_ACCESS", guest);
      const response = await run("/");
      expect(response.status).toBe(307);
      const location = new URL(response.headers.get("location")!);
      expect(location.pathname).toBe("/welcome");
      expect(location.search).toBe("");
    });
  }

  it("keeps the welcome page public", async () => {
    expect((await run("/welcome")).headers.get("location")).toBeNull();
  });

  it("opens the app for a browser that already has a session or a guest cookie", async () => {
    vi.stubEnv("SOULY_GUEST_ACCESS", "true");
    expect((await run("/", "souly_access=a.b.c")).headers.get("location")).toBeNull();
    expect((await run("/", "souly_refresh=r-1")).headers.get("location")).toBeNull();
    expect((await run("/", "souly_guest=g-1")).headers.get("location")).toBeNull();
  });

  it("sends a signed-in user from the welcome page to the workspace", async () => {
    const response = await run("/welcome", "souly_refresh=r-1");
    expect(new URL(response.headers.get("location")!).pathname).toBe("/");
  });

  it("does not trust foreign cookies for the landing decision", async () => {
    const response = await run("/", "sb-project-auth-token=whatever");
    expect(new URL(response.headers.get("location")!).pathname).toBe("/welcome");
  });

  it("still protects every other page from signed-out visitors", async () => {
    const response = await run("/datasets");
    expect(new URL(response.headers.get("location")!).pathname).toBe("/login");
  });
});

describe("auth pages for signed-in users", () => {
  it("redirects to the safe next path", async () => {
    const response = await run("/login?next=/reports/r1", "souly_refresh=r-1");
    expect(new URL(response.headers.get("location")!).pathname).toBe("/reports/r1");
  });

  it("never redirects off-site", async () => {
    const response = await run("/login?next=//evil.example/x", "souly_refresh=r-1");
    const location = new URL(response.headers.get("location")!);
    expect(location.host).toBe("localhost:3000");
    expect(location.pathname).toBe("/");
  });

  it("shows the sign-in form after an expired-session bounce", async () => {
    const response = await run("/login?expired=1", "souly_refresh=stale");
    expect(response.headers.get("location")).toBeNull();
  });
});

describe("csrf cookie", () => {
  it("issues a random CSRF cookie when missing and keeps an existing one", async () => {
    const first = await run("/login");
    const cookie = first.cookies.get("souly_csrf");
    expect(cookie?.value).toMatch(/^[0-9a-f]{64}$/);
    expect(cookie?.httpOnly).toBe(false);
    expect(cookie?.sameSite).toBe("lax");

    const second = await run("/login", `souly_csrf=${"f".repeat(64)}`);
    expect(second.cookies.get("souly_csrf")).toBeUndefined();
  });
});
