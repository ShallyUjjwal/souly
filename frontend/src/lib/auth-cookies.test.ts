import { describe, expect, it } from "vitest";

import { clientAddress, normalizeClientIp } from "@/lib/auth-cookies";

function request(headers: Record<string, string>): Request {
  return new Request("http://localhost:3000/api/backend/datasets", { headers });
}

describe("normalizeClientIp", () => {
  it("accepts plain IPv4 and rejects malformed values", () => {
    expect(normalizeClientIp(" 10.0.0.1 ")).toBe("10.0.0.1");
    expect(normalizeClientIp("1.2.3")).toBeUndefined();
    expect(normalizeClientIp("999.1.1.1")).toBeUndefined();
    expect(normalizeClientIp("")).toBeUndefined();
  });

  it("unwraps bracketed IPv6", () => {
    expect(normalizeClientIp("[2001:db8::1]")).toBe("2001:db8::1");
  });
});

describe("clientAddress", () => {
  it("uses the rightmost proxy-vouched hop and ignores a spoofed prefix", () => {
    expect(clientAddress(request({ "x-forwarded-for": "1.1.1.1, 203.0.113.9" }))).toBe(
      "203.0.113.9",
    );
    expect(clientAddress(request({ "x-forwarded-for": "203.0.113.9" }))).toBe("203.0.113.9");
    expect(clientAddress(request({ "x-forwarded-for": "[2001:db8::1]:443" }))).toBe(
      "2001:db8::1",
    );
  });

  it("fails closed for unparsable values so the backend uses the socket peer", () => {
    expect(clientAddress(request({ "x-forwarded-for": "not-an-ip" }))).toBeUndefined();
    expect(
      clientAddress(request({ "x-forwarded-for": "garbage, 999.1.1.1" })),
    ).toBeUndefined();
  });

  it("falls back to X-Real-IP", () => {
    expect(clientAddress(request({ "x-real-ip": "198.51.100.7" }))).toBe("198.51.100.7");
    expect(clientAddress(request({}))).toBeUndefined();
  });
});
