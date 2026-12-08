import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/components/landing/guest-entry", () => ({
  GuestEntry: () => <button type="button">Continue as guest</button>,
}));

import WelcomePage from "./page";

afterEach(() => vi.unstubAllEnvs());

describe("welcome page", () => {
  it("offers guest access, sign-in and registration when guests are enabled", () => {
    vi.stubEnv("SOULY_GUEST_ACCESS", "true");
    render(<WelcomePage />);
    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    expect(screen.getByText("Souly AI")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /continue as guest/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^sign in$/i })).toHaveAttribute("href", "/login");
    expect(screen.getByRole("link", { name: /create account/i })).toHaveAttribute("href", "/register");
  });

  it("hides the guest option when guest access is off", () => {
    vi.stubEnv("SOULY_GUEST_ACCESS", "false");
    render(<WelcomePage />);
    expect(screen.queryByRole("button", { name: /continue as guest/i })).toBeNull();
    expect(screen.getByRole("link", { name: /^sign in$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /create account/i })).toBeInTheDocument();
  });
});
