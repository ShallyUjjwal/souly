import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthShell } from "@/components/auth/auth-shell";
import { LoginForm } from "@/components/auth/login-form";

export const metadata: Metadata = { title: "Sign in" };

function LoginFallback() {
  return (
    <div className="space-y-4" aria-busy="true">
      <div className="h-9 animate-pulse rounded-lg bg-surface-muted" />
      <div className="h-9 animate-pulse rounded-lg bg-surface-muted" />
      <div className="h-9 animate-pulse rounded-lg bg-surface-muted" />
    </div>
  );
}

export default function LoginPage() {
  return (
    <AuthShell
      title="Welcome back"
      subtitle="Sign in to your workspace and pick up where you left off."
      footer={<>Protected analysis for every workspace.</>}
    >
      <Suspense fallback={<LoginFallback />}>
        <LoginForm />
      </Suspense>
    </AuthShell>
  );
}
