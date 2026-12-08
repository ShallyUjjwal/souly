import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const apiMock = vi.hoisted(() => ({
  listRecentAnalyses: vi.fn(),
  getMe: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  getCachedAnalysisEntries: () => [],
}));

import { MobileSidebar } from "./sidebar";

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.listRecentAnalyses.mockResolvedValue([]);
  apiMock.getMe.mockResolvedValue(null);
});

describe("MobileSidebar", () => {
  it("uses inert instead of aria-hidden while closed", () => {
    const { container } = render(<MobileSidebar open={false} onClose={vi.fn()} />);
    const root = container.firstElementChild as HTMLElement;

    expect(root).toHaveAttribute("inert");
    expect(root).not.toHaveAttribute("aria-hidden");
  });

  it("moves focus out before closing the dialog", async () => {
    const trigger = document.createElement("button");
    trigger.textContent = "Open navigation";
    document.body.appendChild(trigger);
    trigger.focus();
    const onClose = vi.fn();

    render(<MobileSidebar open onClose={onClose} />);
    await waitFor(() =>
      expect(document.activeElement).not.toBe(trigger),
    );

    fireEvent.click(screen.getByRole("button", { name: "Close navigation" }));

    expect(onClose).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(trigger);
    trigger.remove();
  });
});