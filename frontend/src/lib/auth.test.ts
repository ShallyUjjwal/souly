import { describe, expect, it } from "vitest";

import { authErrorMessage, safeNextPath } from "@/lib/auth";

describe("safeNextPath", () => {
  it("keeps relative app paths and rejects external or protocol-relative URLs", () => {
    expect(safeNextPath("/reports/r1?tab=blocks")).toBe("/reports/r1?tab=blocks");
    expect(safeNextPath("https://evil.example")).toBe("/");
    expect(safeNextPath("//evil.example")).toBe("/");
    expect(safeNextPath("javascript:alert(1)")).toBe("/");
    expect(safeNextPath("/\\evil.example")).toBe("/");
    expect(safeNextPath("/ok\nheader")).toBe("/");
    expect(safeNextPath(null)).toBe("/");
  });
});

describe("authErrorMessage", () => {
  it("maps Souly error codes and never echoes internals", () => {
    expect(authErrorMessage({ code: "INVALID_CREDENTIALS" })).toMatch(/doesn't match an account/i);
    expect(authErrorMessage({ code: "EMAIL_NOT_VERIFIED" })).toMatch(/confirm your email/i);
    expect(authErrorMessage({ code: "AUTH_RATE_LIMITED" })).toMatch(/too many attempts/i);
    expect(authErrorMessage({ code: "EMAIL_ALREADY_REGISTERED" })).toMatch(/already exists/i);
    expect(authErrorMessage({ code: "BACKEND_NOT_CONFIGURED" })).toMatch(/not configured/i);
    expect(authErrorMessage({ code: "WEAK_PASSWORD" })).toMatch(/12 characters/);
    expect(authErrorMessage(new Error("provider-internal-sentinel"))).not.toContain(
      "provider-internal-sentinel",
    );
    expect(authErrorMessage({ code: "SOMETHING_ELSE", message: "internal-detail" })).toBe(
      "Authentication failed. Please try again.",
    );
  });
});
