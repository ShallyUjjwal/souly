import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useAutosave } from "@/lib/use-autosave";

function deferred<T = void>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("useAutosave", () => {
  it("saves the latest value once after the debounce", async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() => useAutosave<string>(save, { delay: 500 }));

    act(() => {
      result.current.schedule("a");
      result.current.schedule("ab");
      result.current.schedule("abc");
    });
    expect(result.current.status).toBe("pending");
    expect(save).not.toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    expect(save).toHaveBeenCalledTimes(1);
    expect(save).toHaveBeenCalledWith("abc");
    expect(result.current.status).toBe("saved");
  });

  it("flushes a pending change when the component unmounts", () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const { result, unmount } = renderHook(() => useAutosave<string>(save, { delay: 700 }));

    act(() => result.current.schedule("typed just before leaving"));
    unmount();
    expect(save).toHaveBeenCalledWith("typed just before leaving");
  });

  it("does not save on unmount when nothing is pending", () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const { unmount } = renderHook(() => useAutosave<string>(save));
    unmount();
    expect(save).not.toHaveBeenCalled();
  });

  it("never runs two saves at once and saves edits made during a save", async () => {
    const first = deferred();
    const save = vi.fn().mockReturnValueOnce(first.promise).mockResolvedValue(undefined);
    const { result } = renderHook(() => useAutosave<string>(save, { delay: 100 }));

    act(() => result.current.schedule("one"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    expect(save).toHaveBeenCalledTimes(1);
    expect(result.current.status).toBe("saving");

    act(() => result.current.schedule("two"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    // The first request is still in flight: the second waits for it.
    expect(save).toHaveBeenCalledTimes(1);

    await act(async () => {
      first.resolve();
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(save).toHaveBeenCalledTimes(2);
    expect(save).toHaveBeenLastCalledWith("two");
    expect(result.current.status).toBe("saved");
  });

  it("keeps the unsaved value after a failure and saves it on retry", async () => {
    const save = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue(undefined);
    const { result } = renderHook(() => useAutosave<string>(save, { delay: 100 }));

    act(() => result.current.schedule("draft"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    expect(result.current.status).toBe("error");
    expect(result.current.error).toBeInstanceOf(Error);
    expect(result.current.hasUnsaved).toBe(true);

    await act(async () => {
      await result.current.retry();
    });
    expect(save).toHaveBeenCalledTimes(2);
    expect(save).toHaveBeenLastCalledWith("draft");
    expect(result.current.status).toBe("saved");
    expect(result.current.hasUnsaved).toBe(false);
  });

  it("does not retry automatically after a failure", async () => {
    const save = vi.fn().mockRejectedValue(new Error("offline"));
    const { result } = renderHook(() => useAutosave<string>(save, { delay: 100 }));

    act(() => result.current.schedule("draft"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(save).toHaveBeenCalledTimes(1);
    expect(result.current.status).toBe("error");
  });

  it("warns before the page unloads while a change is unsaved", async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() => useAutosave<string>(save, { delay: 100 }));

    const clean = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(clean);
    expect(clean.defaultPrevented).toBe(false);

    act(() => result.current.schedule("unsaved"));
    const dirty = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(dirty);
    expect(dirty.defaultPrevented).toBe(true);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    const saved = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(saved);
    expect(saved.defaultPrevented).toBe(false);
  });

  it("flush saves immediately without waiting for the debounce", async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() => useAutosave<string>(save, { delay: 10_000 }));

    act(() => result.current.schedule("now"));
    await act(async () => {
      await result.current.flush();
    });
    expect(save).toHaveBeenCalledWith("now");
    expect(result.current.status).toBe("saved");
  });

  it("cancel drops a pending change without saving it", async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const { result, unmount } = renderHook(() => useAutosave<string>(save, { delay: 100 }));

    act(() => result.current.schedule("discard me"));
    act(() => result.current.cancel());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500);
    });
    unmount();
    expect(save).not.toHaveBeenCalled();
  });
});
