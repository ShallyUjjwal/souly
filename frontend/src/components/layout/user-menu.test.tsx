import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({
  router: { push: vi.fn(), replace: vi.fn(), refresh: vi.fn(), prefetch: vi.fn(), back: vi.fn() },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => nav.router,
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/",
  useParams: () => ({}),
}));

import { UserMenu } from "./user-menu";

const CSRF = "f".repeat(64);
const WORKSPACE = "11111111-2222-3333-4444-555555555555";
const fetchMock = vi.fn();

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

const ME = {
  authenticated: true,
  email: "ada@example.com",
  display_name: "Ada Lovelace",
  current_workspace_id: WORKSPACE,
  workspaces: [{ id: WORKSPACE, name: "Analytics", role: "owner" }],
};

beforeEach(() => {
  Object.values(nav.router).forEach((fn) => fn.mockReset());
  document.cookie = `souly_csrf=${CSRF}; path=/`;
  document.cookie = `souly_workspace_id=${WORKSPACE}; path=/`;
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("UserMenu session restoration", () => {
  it("restores the signed-in user from /auth/me on load", async () => {
    fetchMock.mockResolvedValue(json(200, ME));
    render(<UserMenu />);
    expect(await screen.findByText("AL")).toBeInTheDocument();
    const [url] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("/api/backend/auth/me");
  });

  it("offers sign-in when the browser is a guest or the session is gone", async () => {
    fetchMock.mockResolvedValue(json(200, { authenticated: false, workspaces: [] }));
    render(<UserMenu />);
    expect(await screen.findByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
  });

  it("falls back to signed-out when the session check fails", async () => {
    fetchMock.mockResolvedValue(json(401, { error: { code: "UNAUTHORIZED", message: "no" } }));
    render(<UserMenu />);
    expect(await screen.findByRole("link", { name: "Sign in" })).toBeInTheDocument();
  });
});

describe("UserMenu logout", () => {
  it("revokes the session via the BFF, clears the workspace and returns to sign-in", async () => {
    fetchMock.mockImplementation(async (url: string) =>
      url === "/api/auth/logout" ? new Response(null, { status: 204 }) : json(200, ME),
    );
    render(<UserMenu />);
    fireEvent.click(await screen.findByRole("button", { expanded: false }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Sign out" }));

    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/login"));
    const logout = fetchMock.mock.calls.find(([url]) => url === "/api/auth/logout")!;
    expect(logout[1].method).toBe("POST");
    expect(logout[1].headers["x-csrf-token"]).toBe(CSRF);
    expect(document.cookie).not.toContain("souly_workspace_id=");
    expect(nav.router.refresh).toHaveBeenCalled();
  });

  it("still leaves the app signed out when the server call fails", async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (url === "/api/auth/logout") throw new TypeError("offline");
      return json(200, ME);
    });
    render(<UserMenu />);
    fireEvent.click(await screen.findByRole("button", { expanded: false }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Sign out" }));
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/login"));
  });
});
