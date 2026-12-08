"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import { authErrorMessage, MIN_PASSWORD_LENGTH } from "@/lib/auth";
import { authClient } from "@/lib/auth-client";
import { clearWorkspaceId } from "@/lib/workspace";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function ResetPasswordForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  // The single-use token from the emailed link. It is sent once to the BFF and
  // never stored in the browser.
  const token = searchParams.get("token") ?? "";
  const [password, setPassword] = React.useState("");
  const [confirm, setConfirm] = React.useState("");
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  if (!token) {
    return (
      <div className="space-y-4 text-sm leading-relaxed text-muted-foreground">
        <p role="alert" className="rounded-lg bg-destructive-muted px-3 py-2 text-xs text-destructive">
          This page needs the link from your password email.
        </p>
        <Link href="/forgot-password" className="inline-block font-medium text-accent hover:underline">
          Request a new link
        </Link>
      </div>
    );
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (password.length < MIN_PASSWORD_LENGTH) {
      setError(`Use a password with at least ${MIN_PASSWORD_LENGTH} characters.`);
      return;
    }
    if (password !== confirm) {
      setError("The passwords don't match.");
      return;
    }

    setLoading(true);
    try {
      await authClient.resetPassword(token, password);
      // Every session for the account was revoked; start clean.
      clearWorkspaceId();
      router.replace("/login?reset=1");
      router.refresh();
    } catch (err) {
      setError(authErrorMessage(err));
      setLoading(false);
    }
  }

  return (
    <div className="space-y-5">
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="space-y-1.5">
          <label htmlFor="reset-password" className="text-sm font-medium">New password</label>
          <Input
            id="reset-password"
            type="password"
            autoComplete="new-password"
            required
            minLength={MIN_PASSWORD_LENGTH}
            maxLength={128}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder={`At least ${MIN_PASSWORD_LENGTH} characters`}
          />
        </div>
        <div className="space-y-1.5">
          <label htmlFor="reset-confirm" className="text-sm font-medium">Confirm new password</label>
          <Input
            id="reset-confirm"
            type="password"
            autoComplete="new-password"
            required
            minLength={MIN_PASSWORD_LENGTH}
            maxLength={128}
            value={confirm}
            onChange={(event) => setConfirm(event.target.value)}
            placeholder="Repeat your password"
          />
        </div>

        {error ? (
          <p role="alert" className="text-sm text-destructive">{error}</p>
        ) : null}

        <Button type="submit" className="w-full" loading={loading}>
          Update password
        </Button>
      </form>

      <p className="text-center text-sm text-muted-foreground">
        Recovery link expired?{" "}
        <Link href="/forgot-password" className="font-medium text-accent hover:underline">
          Request another
        </Link>
      </p>
    </div>
  );
}
