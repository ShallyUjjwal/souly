import { describe, expect, it } from "vitest";

import { authErrorMessage, safeNextPath } from "@/lib/auth";

describe("safeNextPath", () => {
  it("keeps relative app paths and rejects external or protocol-relative URLs", () => {
    expect(safeNextPath("/reports/r1?tab=blocks")).toBe("/reports/r1?tab=blocks");
    expect(safeNextPath("https://evil.example")).toBe("/");
    expect(safeNextPath("//evil.example")).toBe("/");
    expect(safeNextPath("javascript:alert(1)")).toBe("/");
    expect(safeNextPath(null)).toBe("/");
  });
});

describe("authErrorMessage", () => {
  it("does not echo provider internals", () => {
    expect(authErrorMessage(new Error("Invalid login credentials"))).toMatch(
      /doesn't match an account/i,
    );
    expect(authErrorMessage(new Error("Email not confirmed"))).toMatch(/confirm your email/i);
    expect(authErrorMessage(new Error("Authentication is not configured"))).toMatch(
      /not configured/i,
    );
  });
});
