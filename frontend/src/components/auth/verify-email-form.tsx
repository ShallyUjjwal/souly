"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";

import { authErrorMessage } from "@/lib/auth";
import { authClient } from "@/lib/auth-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type State = "verifying" | "verified" | "failed" | "missing";

/**
 * Confirms the address from the emailed link. Verification is an explicit
 * button press rather than automatic on load, so link scanners that prefetch
 * URLs cannot consume or probe the link on the user's behalf.
 */
export function VerifyEmailForm() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const [state, setState] = React.useState<State>(token ? "verifying" : "missing");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [email, setEmail] = React.useState("");
  const [resent, setResent] = React.useState(false);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await authClient.verifyEmail(token);
      setState("verified");
    } catch (err) {
      setError(authErrorMessage(err));
      setState("failed");
    } finally {
      setBusy(false);
    }
  }

  async function resend(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await authClient.resendVerification(email);
      setResent(true);
    } catch (err) {
      setError(authErrorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (state === "verified") {
    return (
      <div className="space-y-4 text-sm">
        <p role="status" className="rounded-lg bg-success-muted px-3 py-2 text-xs text-success">
          Your email address is confirmed.
        </p>
        <Link href="/login?verified=1" className="inline-block font-medium text-accent hover:underline">
          Continue to sign in
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {state === "verifying" ? (
        <Button type="button" className="w-full" loading={busy} onClick={confirm}>
          Confirm my email
        </Button>
      ) : null}

      {error ? (
        <p role="alert" className="text-sm text-destructive">{error}</p>
      ) : null}

      {state === "missing" || state === "failed" ? (
        resent ? (
          <p role="status" className="rounded-lg bg-success-muted px-3 py-2 text-xs text-success">
            If that address has an unconfirmed account, a new link is on its way.
          </p>
        ) : (
          <form onSubmit={resend} className="space-y-3">
            <label htmlFor="verify-email" className="text-sm font-medium">
              Need a new confirmation link?
            </label>
            <Input
              id="verify-email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="you@company.com"
            />
            <Button type="submit" variant="outline" className="w-full" loading={busy}>
              Send a new link
            </Button>
          </form>
        )
      ) : null}

      <p className="text-center text-sm text-muted-foreground">
        <Link href="/login" className="font-medium text-accent hover:underline">
          Back to sign in
        </Link>
      </p>
    </div>
  );
}
