import type { Metadata } from "next";
import Link from "next/link";
import { ShieldCheck } from "lucide-react";

import { GuestEntry } from "@/components/landing/guest-entry";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Welcome" };
// Guest availability is a runtime deployment setting, not a build-time one.
export const dynamic = "force-dynamic";

const highlights = [
  "Verified analysis, never guessed numbers",
  "Every answer traces back to an executed query",
  "Private, isolated workspaces",
];

export default function WelcomePage() {
  const guestEnabled = process.env.SOULY_GUEST_ACCESS === "true";

  return (
    <main className="flex min-h-dvh items-center justify-center bg-background px-4 py-12">
      <div className="w-full max-w-md text-center">
        <div className="inline-flex items-center gap-2.5" aria-label="Souly AI">
          <span className="flex size-9 items-center justify-center rounded-lg bg-accent text-base font-bold text-accent-foreground">
            S
          </span>
          <span className="text-base font-semibold tracking-[-0.02em]">Souly AI</span>
        </div>

        <h1 className="mt-8 text-page font-semibold tracking-[-0.035em]">
          Ask your data. Get verified answers.
        </h1>
        <p className="mx-auto mt-3 max-w-sm text-[14px] leading-6 text-muted-foreground">
          Upload a CSV or Excel file, ask a question in plain English, and get a chart, the SQL
          that produced it, and an insight you can trust.
        </p>

        <div className="mt-8 rounded-panel border border-border bg-surface p-5 shadow-panel">
          <div className="space-y-3">
            {guestEnabled ? <GuestEntry /> : null}
            <Link
              href="/login"
              className={cn(
                buttonVariants({ variant: guestEnabled ? "outline" : "default", size: "lg" }),
                "w-full",
              )}
            >
              Sign in
            </Link>
            <Link
              href="/register"
              className={cn(buttonVariants({ variant: "ghost", size: "lg" }), "w-full")}
            >
              Create account
            </Link>
          </div>
          {guestEnabled ? (
            <p className="mt-4 text-[12px] leading-5 text-subtle-foreground">
              Guest sessions are temporary and private to this browser. Create an account to keep
              your work.
            </p>
          ) : null}
        </div>

        <ul className="mt-8 space-y-2" aria-label="What Souly gives you">
          {highlights.map((item) => (
            <li
              key={item}
              className="flex items-center justify-center gap-2 text-[11px] text-subtle-foreground"
            >
              <ShieldCheck className="size-3" aria-hidden />
              {item}
            </li>
          ))}
        </ul>
      </div>
    </main>
  );
}
