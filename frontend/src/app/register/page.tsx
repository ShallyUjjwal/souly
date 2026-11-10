import type { Metadata } from "next";

import { AuthShell } from "@/components/auth/auth-shell";
import { RegisterForm } from "@/components/auth/register-form";

export const metadata: Metadata = { title: "Create account" };

export default function RegisterPage() {
  return (
    <AuthShell
      title="Create your workspace"
      subtitle="Start asking questions about your data with verified answers."
      footer={<>One personal workspace is created for you automatically.</>}
    >
      <RegisterForm />
    </AuthShell>
  );
}
