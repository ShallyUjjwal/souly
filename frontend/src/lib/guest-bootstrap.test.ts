import { describe, expect, it, vi } from "vitest";

import {
  createGuestBootstrapCoordinator,
  GUEST_BOOTSTRAP_HEADER,
  guestBootstrapKey,
  guestBootstrapKeyFrom,
} from "@/lib/guest-bootstrap";

describe("guest bootstrap coordination", () => {
  it("shares one in-flight session request across concurrent callers", async () => {
    let resolve!: (value: string | undefined) => void;
    const load = vi.fn(
      () => new Promise<string | undefined>((done) => (resolve = done)),
    );
    const coordinator = createGuestBootstrapCoordinator();

    const first = coordinator.run("browser-tab-key", load);
    const second = coordinator.run("browser-tab-key", load);
    expect(load).toHaveBeenCalledTimes(1);

    resolve("souly_guest=one");
    await expect(first).resolves.toBe("souly_guest=one");
    await expect(second).resolves.toBe("souly_guest=one");
  });

  it("reuses a successful cookie briefly so a late request cannot fork", async () => {
    const load = vi.fn().mockResolvedValue("souly_guest=one");
    const coordinator = createGuestBootstrapCoordinator();

    await coordinator.run("browser-tab-key", load);
    await coordinator.run("browser-tab-key", load);

    expect(load).toHaveBeenCalledTimes(1);
  });

  it("does not cache a failed initialization and retries safely", async () => {
    const load = vi
      .fn()
      .mockRejectedValueOnce(new Error("backend unavailable"))
      .mockResolvedValueOnce("souly_guest=retry");
    const coordinator = createGuestBootstrapCoordinator();

    await expect(coordinator.run("browser-tab-key", load)).rejects.toThrow(
      "backend unavailable",
    );
    await expect(coordinator.run("browser-tab-key", load)).resolves.toBe(
      "souly_guest=retry",
    );
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("keeps separate browser tabs independent", async () => {
    const loadA = vi.fn().mockResolvedValue("souly_guest=a");
    const loadB = vi.fn().mockResolvedValue("souly_guest=b");
    const coordinator = createGuestBootstrapCoordinator();

    await expect(coordinator.run("tab-a-key", loadA)).resolves.toBe("souly_guest=a");
    await expect(coordinator.run("tab-b-key", loadB)).resolves.toBe("souly_guest=b");

    expect(loadA).toHaveBeenCalledTimes(1);
    expect(loadB).toHaveBeenCalledTimes(1);
  });

  it("expires the short-lived cookie cache so a later load can run again", async () => {
    let now = 0;
    const load = vi
      .fn()
      .mockResolvedValueOnce("souly_guest=one")
      .mockResolvedValueOnce("souly_guest=two");
    const coordinator = createGuestBootstrapCoordinator({
      ttlMs: 10,
      now: () => now,
    });

    await coordinator.run("browser-tab-key", load);
    now = 11;
    await expect(coordinator.run("browser-tab-key", load)).resolves.toBe(
      "souly_guest=two",
    );
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("can drop a cached cookie after an explicit session reset", async () => {
    const load = vi
      .fn()
      .mockResolvedValueOnce("souly_guest=old")
      .mockResolvedValueOnce("souly_guest=new");
    const coordinator = createGuestBootstrapCoordinator();

    await coordinator.run("browser-tab-key", load);
    coordinator.forget("browser-tab-key");
    await expect(coordinator.run("browser-tab-key", load)).resolves.toBe(
      "souly_guest=new",
    );
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("accepts only a valid browser bootstrap header", () => {
    expect(
      guestBootstrapKeyFrom(
        new Request("http://localhost/api/backend/datasets", {
          headers: { [GUEST_BOOTSTRAP_HEADER]: "valid-tab-key" },
        }),
      ),
    ).toBe("valid-tab-key");
    expect(
      guestBootstrapKeyFrom(
        new Request("http://localhost/api/backend/datasets", {
          headers: { [GUEST_BOOTSTRAP_HEADER]: "bad key" },
        }),
      ),
    ).toBeUndefined();
  });

  it("keeps one stable key when session storage is unavailable", () => {
    window.sessionStorage.clear();
    const getItem = vi
      .spyOn(Storage.prototype, "getItem")
      .mockImplementation(() => {
        throw new Error("storage disabled");
      });
    const setItem = vi
      .spyOn(Storage.prototype, "setItem")
      .mockImplementation(() => {
        throw new Error("storage disabled");
      });

    const first = guestBootstrapKey();
    const second = guestBootstrapKey();

    getItem.mockRestore();
    setItem.mockRestore();
    expect(second).toBe(first);
    expect(first).toMatch(/^[A-Za-z0-9_-]{8,128}$/);
  });
});