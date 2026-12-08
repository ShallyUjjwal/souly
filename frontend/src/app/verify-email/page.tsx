import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthShell } from "@/components/auth/auth-shell";
import { VerifyEmailForm } from "@/components/auth/verify-email-form";

export const metadata: Metadata = { title: "Confirm your email" };

export default function VerifyEmailPage() {
  return (
    <AuthShell
      title="Confirm your email"
      subtitle="Confirming your address keeps your account recoverable."
      footer={<>Confirmation links work for a limited time.</>}
    >
      <Suspense fallback={<div className="h-10 animate-pulse rounded-lg bg-surface-muted" aria-busy="true" />}>
        <VerifyEmailForm />
      </Suspense>
    </AuthShell>
  );
}
