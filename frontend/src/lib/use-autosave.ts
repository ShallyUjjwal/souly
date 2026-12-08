"use client";

import * as React from "react";

export type AutosaveStatus = "idle" | "pending" | "saving" | "saved" | "error";

export interface Autosave<T> {
  /** idle → pending (debouncing) → saving → saved | error. */
  status: AutosaveStatus;
  /** The last save failure, kept until the next successful save. */
  error: unknown;
  /** True while a change has not been confirmed by the server. */
  hasUnsaved: boolean;
  /** Queue `value` to be saved after the debounce (the latest value wins). */
  schedule: (value: T) => void;
  /** Save the queued value now; resolves when every queued save is done. */
  flush: () => Promise<void>;
  /** Save the value that last failed (or is queued) again. */
  retry: () => Promise<void>;
  /** Drop a queued change without saving it (e.g. the user reloaded). */
  cancel: () => void;
}

/**
 * Debounced autosave that never silently loses an edit:
 *
 * - saves are serialized: a new save waits for the one in flight, so the
 *   server never sees edits out of order;
 * - a failed save keeps its value queued and reports `error`; it is NOT
 *   retried automatically (the caller shows the error and a retry action);
 * - a queued change is saved when the component unmounts (client-side
 *   navigation, leaving edit mode), and the browser warns before the page
 *   unloads while anything is unsaved.
 *
 * `save` should throw on failure. The latest `save` is always used, so it may
 * read fresh props/refs (for example an `expected_updated_at` version).
 */
export function useAutosave<T>(
  save: (value: T) => Promise<unknown>,
  { delay = 700 }: { delay?: number } = {},
): Autosave<T> {
  const saveRef = React.useRef(save);
  saveRef.current = save;

  const queued = React.useRef<{ value: T } | null>(null);
  const timer = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  const inFlight = React.useRef<Promise<void> | null>(null);
  const mounted = React.useRef(true);

  const [status, setStatus] = React.useState<AutosaveStatus>("idle");
  const [error, setError] = React.useState<unknown>(null);
  const [hasUnsaved, setHasUnsaved] = React.useState(false);

  const update = React.useCallback((next: AutosaveStatus, nextError: unknown = null) => {
    if (!mounted.current) return;
    setStatus(next);
    setError(nextError);
    setHasUnsaved(next !== "saved" && next !== "idle");
  }, []);

  const clearTimer = () => {
    if (timer.current !== null) {
      clearTimeout(timer.current);
      timer.current = null;
    }
  };

  const drain = React.useCallback(async (): Promise<void> => {
    // Serialize: wait for the save already in flight, then take whatever is
    // queued now (edits made during that save included).
    while (inFlight.current) {
      await inFlight.current;
    }
    const next = queued.current;
    if (!next) return;
    queued.current = null;
    update("saving");
    const attempt = (async () => {
      try {
        await saveRef.current(next.value);
      } catch (e) {
        // Keep the failed value unless the user typed something newer.
        if (!queued.current) queued.current = next;
        update("error", e);
        throw e;
      }
    })();
    inFlight.current = attempt.then(
      () => undefined,
      () => undefined,
    );
    try {
      await attempt;
    } catch {
      inFlight.current = null;
      return;
    }
    inFlight.current = null;
    if (queued.current) {
      await drain();
    } else {
      update("saved");
    }
  }, [update]);

  const schedule = React.useCallback(
    (value: T) => {
      queued.current = { value };
      update("pending");
      clearTimer();
      timer.current = setTimeout(() => {
        timer.current = null;
        void drain();
      }, delay);
    },
    [delay, drain, update],
  );

  const flush = React.useCallback(async () => {
    clearTimer();
    await drain();
  }, [drain]);

  const retry = flush;

  const cancel = React.useCallback(() => {
    clearTimer();
    queued.current = null;
    update("idle");
  }, [update]);

  // Warn before the tab closes or reloads with unsaved changes.
  React.useEffect(() => {
    if (!hasUnsaved) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      // Legacy browsers need returnValue set to show the prompt.
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [hasUnsaved]);

  // Unmount (route change, leaving edit mode): save what is still queued.
  React.useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      clearTimer();
      if (queued.current) {
        void drain().catch(() => undefined);
      }
    };
  }, [drain]);

  return { status, error, hasUnsaved, schedule, flush, retry, cancel };
}
