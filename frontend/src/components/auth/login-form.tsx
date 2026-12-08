"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import { authErrorMessage, safeNextPath } from "@/lib/auth";
import { authClient } from "@/lib/auth-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const expired = searchParams.get("expired") === "1";
  const reset = searchParams.get("reset") === "1";
  const verified = searchParams.get("verified") === "1";
  const next = safeNextPath(searchParams.get("next"));

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await authClient.login(email, password);
      router.replace(next);
      router.refresh();
    } catch (err) {
      setError(authErrorMessage(err));
      setLoading(false);
    }
  }

  return (
    <div className="space-y-5">
      {expired ? (
        <p role="status" className="rounded-lg bg-warning-muted px-3 py-2 text-xs leading-relaxed text-warning">
          Your session expired. Sign in again to continue where you left off.
        </p>
      ) : null}
      {verified ? (
        <p role="status" className="rounded-lg bg-success-muted px-3 py-2 text-xs leading-relaxed text-success">
          Your email address is confirmed. Sign in to continue.
        </p>
      ) : null}
      {reset ? (
        <p role="status" className="rounded-lg bg-success-muted px-3 py-2 text-xs leading-relaxed text-success">
          Your password was updated. Sign in with your new password.
        </p>
      ) : null}

      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="space-y-1.5">
          <label htmlFor="login-email" className="text-sm font-medium">Email</label>
          <Input
            id="login-email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@company.com"
          />
        </div>
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="login-password" className="text-sm font-medium">Password</label>
            <Link href="/forgot-password" className="text-xs text-accent hover:underline">
              Forgot password?
            </Link>
          </div>
          <Input
            id="login-password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="Your password"
          />
        </div>

        {error ? (
          <p role="alert" className="text-sm text-destructive">{error}</p>
        ) : null}

        <Button type="submit" className="w-full" loading={loading}>
          Sign in
        </Button>
      </form>

      <p className="text-xs leading-relaxed text-subtle-foreground">
        Had a Souly account before passwords moved into Souly? Use{" "}
        <Link href="/forgot-password" className="text-accent hover:underline">
          Forgot password
        </Link>{" "}
        once to set a password for it.
      </p>

      <p className="text-center text-sm text-muted-foreground">
        New to Souly?{" "}
        <Link href="/register" className="font-medium text-accent hover:underline">
          Create an account
        </Link>
      </p>
    </div>
  );
}
