"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { authErrorMessage, MIN_PASSWORD_LENGTH } from "@/lib/auth";
import { authClient } from "@/lib/auth-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function RegisterForm() {
  const router = useRouter();
  const [name, setName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [confirm, setConfirm] = React.useState("");
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [sent, setSent] = React.useState(false);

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
      const result = await authClient.register(email, password, name);
      if (result.kind === "session") {
        router.replace("/");
        router.refresh();
        return;
      }
      setSent(true);
    } catch (err) {
      setError(authErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  if (sent) {
    return (
      <div className="space-y-4 text-sm leading-relaxed text-muted-foreground">
        <div role="status" className="rounded-lg bg-success-muted px-3 py-2 text-xs text-success">
          Check your inbox
        </div>
        <p>
          We sent a confirmation link to <strong className="font-medium text-foreground">{email}</strong>.
          Open it to finish setting up your workspace.
        </p>
        <p className="text-xs text-subtle-foreground">
          Nothing after a few minutes? Check spam, or request a new link from the confirmation page.
        </p>
        <Link href="/login" className="inline-block font-medium text-accent hover:underline">
          Back to sign in
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="space-y-1.5">
          <label htmlFor="register-name" className="text-sm font-medium">
            Name <span className="font-normal text-subtle-foreground">(optional)</span>
          </label>
          <Input
            id="register-name"
            type="text"
            autoComplete="name"
            maxLength={255}
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Your name"
          />
        </div>
        <div className="space-y-1.5">
          <label htmlFor="register-email" className="text-sm font-medium">Work email</label>
          <Input
            id="register-email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            placeholder="you@company.com"
          />
        </div>
        <div className="space-y-1.5">
          <label htmlFor="register-password" className="text-sm font-medium">Password</label>
          <Input
            id="register-password"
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
          <label htmlFor="register-confirm" className="text-sm font-medium">Confirm password</label>
          <Input
            id="register-confirm"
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
          Create account
        </Button>
      </form>

      <p className="text-center text-sm text-muted-foreground">
        Already have an account?{" "}
        <Link href="/login" className="font-medium text-accent hover:underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
