import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthShell } from "@/components/auth/auth-shell";
import { ResetPasswordForm } from "@/components/auth/reset-password-form";

export const metadata: Metadata = { title: "Choose a new password" };

export default function ResetPasswordPage() {
  return (
    <AuthShell
      title="Choose a new password"
      subtitle="Use at least 12 characters. Signing in again will use your new password."
      footer={<>Need a fresh link? Request another from the sign-in page.</>}
    >
      <Suspense fallback={<div className="h-24 animate-pulse rounded-lg bg-surface-muted" aria-busy="true" />}>
        <ResetPasswordForm />
      </Suspense>
    </AuthShell>
  );
}
