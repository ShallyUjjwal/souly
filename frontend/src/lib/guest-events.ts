/**
 * Guest allowance changes (a dataset landed, a workbook imported) happen in
 * child components while the banner lives in the shell. This event lets the
 * banner re-read its counters without lifting session state into every page.
 */
export const GUEST_USAGE_CHANGED = "souly:guest-usage-changed";

export function notifyGuestUsageChanged(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(GUEST_USAGE_CHANGED));
}
