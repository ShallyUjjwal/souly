import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GuestEntry } from "./guest-entry";

const CSRF = "c".repeat(64);
const fetchMock = vi.fn();

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

beforeEach(() => {
  document.cookie = `souly_csrf=${CSRF}; path=/`;
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => vi.unstubAllGlobals());

describe("GuestEntry", () => {
  it("starts a guest session through the same-origin proxy and then opens the app", async () => {
    fetchMock.mockResolvedValue(json(201, { active: true }));
    const onStarted = vi.fn();
    render(<GuestEntry onStarted={onStarted} />);
    fireEvent.click(screen.getByRole("button", { name: /continue as guest/i }));
    await waitFor(() => expect(onStarted).toHaveBeenCalledTimes(1));
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("/api/backend/guest/session");
    expect(init.method).toBe("POST");
  });

  it("stays on the page and explains when guest access is refused", async () => {
    fetchMock.mockResolvedValue(
      json(403, { error: { code: "GUEST_ACCESS_DISABLED", message: "Guest access is not enabled on this server." } }),
    );
    const onStarted = vi.fn();
    render(<GuestEntry onStarted={onStarted} />);
    fireEvent.click(screen.getByRole("button", { name: /continue as guest/i }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(onStarted).not.toHaveBeenCalled();
  });
});
