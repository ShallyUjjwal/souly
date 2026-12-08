import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const nav = vi.hoisted(() => ({
  search: new URLSearchParams(),
  router: { push: vi.fn(), replace: vi.fn(), refresh: vi.fn(), prefetch: vi.fn(), back: vi.fn() },
}));

vi.mock("next/navigation", () => ({
  useRouter: () => nav.router,
  useSearchParams: () => nav.search,
  usePathname: () => "/",
  useParams: () => ({}),
}));

import { LoginForm } from "./login-form";
import { RegisterForm } from "./register-form";
import { ResetPasswordForm } from "./reset-password-form";
import { ForgotPasswordForm } from "./forgot-password-form";
import { VerifyEmailForm } from "./verify-email-form";

const CSRF = "d".repeat(64);
const fetchMock = vi.fn();

function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

const USER = { authenticated: true, email: "ada@example.com", workspaces: [] };

beforeEach(() => {
  nav.search = new URLSearchParams();
  Object.values(nav.router).forEach((fn) => fn.mockReset());
  document.cookie = `souly_csrf=${CSRF}; path=/`;
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function type(label: RegExp | string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

function lastCall() {
  const [url, init] = fetchMock.mock.calls.at(-1)!;
  return { url: url as string, init: init as RequestInit, body: JSON.parse(String((init as RequestInit).body)) };
}

describe("LoginForm", () => {
  it("signs in through the BFF with the CSRF header and goes to the safe next path", async () => {
    nav.search = new URLSearchParams("next=/reports/r1");
    fetchMock.mockResolvedValue(json(200, { user: USER }));
    render(<LoginForm />);

    type("Email", " ada@example.com ");
    type("Password", "correct horse battery");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/reports/r1"));
    const { url, init, body } = lastCall();
    expect(url).toBe("/api/auth/login");
    expect(init.credentials).toBe("same-origin");
    expect((init.headers as Record<string, string>)["x-csrf-token"]).toBe(CSRF);
    expect(body).toEqual({ email: "ada@example.com", password: "correct horse battery" });
    expect(nav.router.refresh).toHaveBeenCalled();
    // Nothing auth-related is persisted in browser storage.
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it("never redirects off-site from a crafted next parameter", async () => {
    nav.search = new URLSearchParams("next=https://evil.example/steal");
    fetchMock.mockResolvedValue(json(200, { user: USER }));
    render(<LoginForm />);
    type("Email", "ada@example.com");
    type("Password", "correct horse battery");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/"));
  });

  it("shows a generic message for bad credentials and stays on the page", async () => {
    fetchMock.mockResolvedValue(
      json(401, { error: { code: "INVALID_CREDENTIALS", message: "Email or password is incorrect." } }),
    );
    render(<LoginForm />);
    type("Email", "ada@example.com");
    type("Password", "wrong");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/doesn't match an account/i);
    expect(nav.router.replace).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Sign in" })).not.toBeDisabled();
  });

  it("explains rate limiting", async () => {
    fetchMock.mockResolvedValue(
      json(429, { error: { code: "AUTH_RATE_LIMITED", message: "Too many attempts." } }, { "retry-after": "60" }),
    );
    render(<LoginForm />);
    type("Email", "ada@example.com");
    type("Password", "wrong");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/too many/i);
  });

  it("shows the expired-session, verified and reset banners", () => {
    nav.search = new URLSearchParams("expired=1&verified=1&reset=1");
    render(<LoginForm />);
    const banners = screen.getAllByRole("status").map((el) => el.textContent);
    expect(banners.join(" ")).toMatch(/session expired/i);
    expect(banners.join(" ")).toMatch(/email address is confirmed/i);
    expect(banners.join(" ")).toMatch(/password was updated/i);
  });

  it("fetches a CSRF cookie first when the browser has none", async () => {
    document.cookie = "souly_csrf=; path=/; max-age=0";
    fetchMock.mockImplementation(async (url: string) => {
      if (url === "/api/auth/csrf") {
        document.cookie = `souly_csrf=${CSRF}; path=/`;
        return new Response(null, { status: 204 });
      }
      return json(200, { user: USER });
    });
    render(<LoginForm />);
    type("Email", "ada@example.com");
    type("Password", "correct horse battery");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalled());
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual(["/api/auth/csrf", "/api/auth/login"]);
  });
});

describe("RegisterForm", () => {
  function fill(password = "a long passphrase", confirm = password) {
    type(/^Name/, "Ada");
    type("Work email", "ada@example.com");
    type("Password", password);
    type("Confirm password", confirm);
  }

  it("validates length and confirmation before calling the server", async () => {
    render(<RegisterForm />);
    fill("short", "short");
    fireEvent.submit(screen.getByRole("button", { name: "Create account" }).closest("form")!);
    expect(await screen.findByRole("alert")).toHaveTextContent(/at least 12 characters/);

    fill("a long passphrase", "a different phrase");
    fireEvent.submit(screen.getByRole("button", { name: "Create account" }).closest("form")!);
    expect(await screen.findByRole("alert")).toHaveTextContent(/don't match/);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("creates the account and signs straight in", async () => {
    fetchMock.mockResolvedValue(json(201, { user: USER }));
    render(<RegisterForm />);
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/"));
    expect(lastCall().body).toEqual({
      email: "ada@example.com",
      password: "a long passphrase",
      display_name: "Ada",
    });
  });

  it("shows the check-your-inbox state when verification is required", async () => {
    fetchMock.mockResolvedValue(json(202, { status: "verification_required", email: "ada@example.com" }));
    render(<RegisterForm />);
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Check your inbox")).toBeInTheDocument();
    expect(nav.router.replace).not.toHaveBeenCalled();
  });

  it("reports an existing account", async () => {
    fetchMock.mockResolvedValue(
      json(409, { error: { code: "EMAIL_ALREADY_REGISTERED", message: "exists" } }),
    );
    render(<RegisterForm />);
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/already/i);
  });
});

describe("ResetPasswordForm", () => {
  it("asks for the emailed link when the token is missing", () => {
    render(<ResetPasswordForm />);
    expect(screen.getByRole("alert")).toHaveTextContent(/link from your password email/);
    expect(screen.queryByLabelText("New password")).toBeNull();
  });

  it("sends the token once, clears the workspace and returns to sign-in", async () => {
    nav.search = new URLSearchParams(`token=${"t".repeat(43)}`);
    document.cookie = "souly_workspace_id=11111111-2222-3333-4444-555555555555; path=/";
    fetchMock.mockResolvedValue(json(200, { status: "ok" }));
    render(<ResetPasswordForm />);
    type("New password", "a fresh passphrase");
    type("Confirm new password", "a fresh passphrase");
    fireEvent.click(screen.getByRole("button", { name: "Update password" }));
    await waitFor(() => expect(nav.router.replace).toHaveBeenCalledWith("/login?reset=1"));
    expect(document.cookie).not.toContain("souly_workspace_id=");
    expect(lastCall()).toMatchObject({
      url: "/api/auth/reset-password",
      body: { token: "t".repeat(43), new_password: "a fresh passphrase" },
    });
  });

  it("explains an expired or used link", async () => {
    nav.search = new URLSearchParams(`token=${"t".repeat(43)}`);
    fetchMock.mockResolvedValue(json(400, { error: { code: "INVALID_RESET_TOKEN", message: "bad" } }));
    render(<ResetPasswordForm />);
    type("New password", "a fresh passphrase");
    type("Confirm new password", "a fresh passphrase");
    fireEvent.click(screen.getByRole("button", { name: "Update password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/expired|used|invalid/i);
  });
});

describe("ForgotPasswordForm", () => {
  it("always shows the same confirmation", async () => {
    fetchMock.mockResolvedValue(json(202, { status: "ok" }));
    render(<ForgotPasswordForm />);
    type("Email", "nobody@example.com");
    fireEvent.click(screen.getByRole("button", { name: /send|reset|recovery/i }));
    expect(await screen.findByText("Recovery email sent")).toBeInTheDocument();
    expect(lastCall()).toMatchObject({ url: "/api/auth/forgot-password", body: { email: "nobody@example.com" } });
  });
});

describe("VerifyEmailForm", () => {
  it("confirms only after an explicit click", async () => {
    nav.search = new URLSearchParams(`token=${"v".repeat(43)}`);
    fetchMock.mockResolvedValue(json(200, { status: "ok" }));
    render(<VerifyEmailForm />);
    expect(fetchMock).not.toHaveBeenCalled();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Confirm my email" }));
    });
    expect(await screen.findByText(/email address is confirmed/)).toBeInTheDocument();
    expect(lastCall()).toMatchObject({ url: "/api/auth/verify-email", body: { token: "v".repeat(43) } });
  });

  it("offers a new link when the token is invalid", async () => {
    nav.search = new URLSearchParams(`token=${"v".repeat(43)}`);
    fetchMock.mockResolvedValueOnce(
      json(400, { error: { code: "INVALID_VERIFICATION_TOKEN", message: "bad" } }),
    );
    fetchMock.mockResolvedValueOnce(json(202, { status: "ok" }));
    render(<VerifyEmailForm />);
    fireEvent.click(screen.getByRole("button", { name: "Confirm my email" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    type("Need a new confirmation link?", "ada@example.com");
    fireEvent.click(screen.getByRole("button", { name: "Send a new link" }));
    expect(await screen.findByText(/new link is on its way/)).toBeInTheDocument();
    expect(lastCall()).toMatchObject({ url: "/api/auth/resend-verification", body: { email: "ada@example.com" } });
  });
});
