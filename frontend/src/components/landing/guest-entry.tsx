"use client";

import * as React from "react";

import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";

/**
 * Starts (or resumes) this browser's guest session, then opens the app.
 *
 * Uses the existing POST /guest/session endpoint through the same-origin
 * proxy. The session cookie is HttpOnly and set by the server; nothing about
 * the session is stored by this component.
 */
export function GuestEntry({
  onStarted = () => window.location.assign("/"),
}: {
  onStarted?: () => void;
}) {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      await api.startGuestSession();
      onStarted();
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.friendlyMessage
          : "A guest session could not be started. Try again, or sign in.",
      );
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      <Button size="lg" className="w-full" loading={busy} onClick={start}>
        Continue as guest
      </Button>
      {error ? (
        <p role="alert" className="text-center text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
