import type { Metadata } from "next";

import { AuthShell } from "@/components/auth/auth-shell";
import { ForgotPasswordForm } from "@/components/auth/forgot-password-form";

export const metadata: Metadata = { title: "Reset password" };

export default function ForgotPasswordPage() {
  return (
    <AuthShell
      title="Reset your password"
      subtitle="Enter your account email and we'll send a secure recovery link."
      footer={<>Recovery is handled by our identity provider, never stored by Souly.</>}
    >
      <ForgotPasswordForm />
    </AuthShell>
  );
}
