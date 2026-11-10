import type { Metadata } from "next";

import { AuthShell } from "@/components/auth/auth-shell";
import { ResetPasswordForm } from "@/components/auth/reset-password-form";

export const metadata: Metadata = { title: "Choose a new password" };

export default function ResetPasswordPage() {
  return (
    <AuthShell
      title="Choose a new password"
      subtitle="Use at least 8 characters. Signing in again will use your new password."
      footer={<>Need a fresh link? Request another from the sign-in page.</>}
    >
      <ResetPasswordForm />
    </AuthShell>
  );
}
