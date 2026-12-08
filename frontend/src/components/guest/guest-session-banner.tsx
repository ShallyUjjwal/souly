"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, CircleUserRound, Info, MoveRight, X } from "lucide-react";

import { api, ApiError, type GuestSessionInfo, type GuestTransferPreview } from "@/lib/api";
import { GUEST_USAGE_CHANGED } from "@/lib/guest-events";
import { Button } from "@/components/ui/button";

/**
 * The guest presence in the app shell.
 *
 * It states the session-scoped limit plainly, shows the remaining allowance,
 * always offers an account, and offers a *consented* transfer when a signed-in
 * user still has guest work. Nothing here transfers automatically.
 */
export function GuestSessionBanner() {
  const [enabled, setEnabled] = React.useState(false);
  const [session, setSession] = React.useState<GuestSessionInfo | null>(null);
  const [authenticated, setAuthenticated] = React.useState(false);
  const [expired, setExpired] = React.useState(false);
  // "No session yet" and "the session ended" are different states: an
  // in-flight or failed lookup must never tell a working guest they expired.
  const [loaded, setLoaded] = React.useState(false);
  const [preview, setPreview] = React.useState<GuestTransferPreview | null>(null);
  const [dialogOpen, setDialogOpen] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [message, setMessage] = React.useState<string | null>(null);
  const [dismissed, setDismissed] = React.useState(false);

  const loadGuest = React.useCallback(async () => {
    try {
      const info = await api.getGuestSession();
      if (info.active === false) {
        setExpired(true);
        setSession(null);
        return;
      }
      setSession(info);
      setExpired(false);
    } catch (caught) {
      if (caught instanceof ApiError) {
        if (caught.code === "GUEST_SESSION_EXPIRED" || caught.code === "GUEST_SESSION_REQUIRED") {
          setExpired(true);
          setSession(null);
        }
        // Any other failure leaves the last known state alone.
      }
    } finally {
      setLoaded(true);
    }
  }, []);

  // Uploads and imports land in other components; re-read the allowance when
  // they announce a change instead of waiting for a navigation.
  React.useEffect(() => {
    function onUsageChanged() {
      void loadGuest();
    }
    window.addEventListener(GUEST_USAGE_CHANGED, onUsageChanged);
    return () => window.removeEventListener(GUEST_USAGE_CHANGED, onUsageChanged);
  }, [loadGuest]);

  React.useEffect(() => {
    let alive = true;
    async function load() {
      try {
        const config = await api.guestConfig();
        if (!alive) return;
        setEnabled(config.enabled);
        if (!config.enabled) return;

        const me = await api.getMe().catch(() => null);
        if (!alive) return;
        setAuthenticated(Boolean(me?.authenticated));
        await loadGuest();

        if (me?.authenticated) {
          // Signed in with a guest cookie still present: offer, never move.
          const pending = await api.guestTransferPreview().catch(() => null);
          if (alive) setPreview(pending);
        }
      } catch {
        // Guest UI is additive; a failure here must not break the shell.
      }
    }
    void load();
    return () => {
      alive = false;
    };
  }, [loadGuest]);

  async function startFresh() {
    setBusy(true);
    setMessage(null);
    try {
      const info = await api.startGuestSession();
      setSession(info);
      setExpired(false);
      window.location.reload();
    } catch (caught) {
      setMessage(
        caught instanceof ApiError ? caught.friendlyMessage : "A guest session could not be started.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function confirmTransfer() {
    setBusy(true);
    setMessage(null);
    try {
      const key =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `guest-${Date.now()}`;
      const result = await api.transferGuestWork(key);
      setPreview(null);
      setDialogOpen(false);
      setMessage(
        `Moved ${result.dataset_count} dataset${result.dataset_count === 1 ? "" : "s"} and ` +
          `${result.conversation_count} conversation${result.conversation_count === 1 ? "" : "s"} ` +
          "into your account.",
      );
      await loadGuest();
    } catch (caught) {
      setMessage(
        caught instanceof ApiError ? caught.friendlyMessage : "The transfer could not be completed.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function decline() {
    setBusy(true);
    try {
      await api.declineGuestTransfer();
    } catch {
      // Declining is best-effort audit; the guest session is untouched either way.
    }
    setDialogOpen(false);
    setPreview(null);
    setBusy(false);
  }

  if (!enabled || dismissed) return null;

  if (authenticated) {
    if (!preview?.transferable) {
      return message ? (
        <div className="border-b border-border bg-surface-muted px-4 py-2 text-xs text-foreground">
          {message}
        </div>
      ) : null;
    }
    return (
      <div className="border-b border-accent/30 bg-accent/5 px-4 py-2.5">
        <div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-3 gap-y-2 text-xs">
          <MoveRight className="size-3.5 shrink-0 text-accent" aria-hidden />
          <span className="text-foreground">
            You still have guest work from this browser:{" "}
            <strong className="font-semibold">
              {preview.dataset_count} dataset{preview.dataset_count === 1 ? "" : "s"}
            </strong>{" "}
            and {preview.conversation_count} conversation
            {preview.conversation_count === 1 ? "" : "s"}.
          </span>
          <div className="ml-auto flex items-center gap-2">
            <Button size="sm" variant="outline" onClick={() => setDialogOpen(true)} disabled={busy}>
              Review transfer
            </Button>
            <button
              type="button"
              onClick={() => setDismissed(true)}
              className="rounded p-1 text-subtle-foreground hover:text-foreground"
              aria-label="Dismiss transfer offer"
            >
              <X className="size-3.5" aria-hidden />
            </button>
          </div>
        </div>
        {dialogOpen ? (
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Move guest work into your account"
            className="mx-auto mt-3 max-w-[1240px] rounded-panel border border-border bg-surface p-4"
          >
            <h2 className="text-sm font-semibold">Move guest work into this account?</h2>
            <p className="mt-1 text-xs leading-5 text-muted-foreground">
              This will move {preview.dataset_count} dataset
              {preview.dataset_count === 1 ? "" : "s"}, {preview.conversation_count} conversation
              {preview.conversation_count === 1 ? "" : "s"} and {preview.analysis_count} recorded
              analys{preview.analysis_count === 1 ? "is" : "es"} into your workspace. It happens
              once and cannot be undone.
            </p>
            {preview.dataset_names.length > 0 ? (
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {preview.dataset_names.map((name) => (
                  <li
                    key={name}
                    className="rounded-control border border-border bg-surface-muted px-2 py-0.5 text-[11px] text-muted-foreground"
                  >
                    {name}
                  </li>
                ))}
              </ul>
            ) : null}
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button size="sm" onClick={confirmTransfer} disabled={busy}>
                Move into my account
              </Button>
              <Button size="sm" variant="ghost" onClick={decline} disabled={busy}>
                Not now
              </Button>
              <span className="text-[11px] text-subtle-foreground">
                Nothing moves unless you choose it.
              </span>
            </div>
            {message ? <p className="mt-2 text-xs text-foreground">{message}</p> : null}
          </div>
        ) : null}
      </div>
    );
  }

  return (
    <div className="border-b border-border bg-surface-muted px-4 py-2">
      <div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-3 gap-y-1.5 text-[11px]">
        <Info className="size-3.5 shrink-0 text-subtle-foreground" aria-hidden />
        {!loaded && !session ? (
          <span className="text-subtle-foreground">Preparing your guest session…</span>
        ) : expired || !session ? (
          <>
            <span className="text-foreground">
              Your guest session ended. Guest history lasts for this browser session only.
            </span>
            <Button size="sm" variant="outline" onClick={startFresh} disabled={busy}>
              Start a new guest session
            </Button>
          </>
        ) : (
          <>
            <span className="text-foreground">
              <strong className="font-semibold">Guest session</strong> · saved for this browser
              session only.
            </span>
            <span className="hidden text-subtle-foreground sm:inline">
              Datasets {session.limits.datasets_used}/{session.limits.datasets_limit} ·
              Uploads {session.limits.uploads_used}/{session.limits.uploads_limit} this hour ·
              Analyses {session.limits.analyses_used}/{session.limits.analyses_limit} this hour
            </span>
            <span className="text-subtle-foreground sm:hidden">
              {session.limits.datasets_used}/{session.limits.datasets_limit} datasets
            </span>
          </>
        )}
        <div className="ml-auto flex items-center gap-2">
          <Link
            href="/register"
            className="inline-flex items-center gap-1 rounded-control border border-border bg-surface px-2 py-1 font-medium text-foreground hover:border-border-strong"
          >
            <CircleUserRound className="size-3" aria-hidden />
            Create account
            <ArrowRight className="size-3" aria-hidden />
          </Link>
          <Link href="/login" className="text-muted-foreground hover:text-foreground">
            Sign in
          </Link>
        </div>
      </div>
    </div>
  );
}
