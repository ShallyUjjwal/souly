import Link from "next/link";
import { ShieldCheck } from "lucide-react";

const features = [
  "Verified analysis, never guessed numbers",
  "Workspace-isolated datasets and reports",
  "A calm, focused place to think",
];

export function AuthShell({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-background px-4 py-12">
      <div className="w-full max-w-[22rem]">
        <div className="mb-7 text-center">
          <Link
            href="/"
            className="inline-flex items-center gap-2.5 rounded-md"
            aria-label="Souly home"
          >
            <span className="flex size-8 items-center justify-center rounded-lg bg-accent text-sm font-bold text-accent-foreground">
              S
            </span>
            <span className="text-[15px] font-semibold tracking-[-0.02em]">Souly</span>
          </Link>
          <h1 className="mt-7 text-page font-semibold tracking-[-0.035em]">{title}</h1>
          <p className="mx-auto mt-2 max-w-xs text-[13px] leading-6 text-muted-foreground">
            {subtitle}
          </p>
        </div>

        <div className="rounded-panel border border-border bg-surface p-5 shadow-panel">
          {children}
        </div>

        {footer ? (
          <div className="mt-4 text-center text-[13px] text-muted-foreground">{footer}</div>
        ) : null}

        <ul className="mt-9 space-y-2" aria-label="What Souly gives you">
          {features.map((feature) => (
            <li
              key={feature}
              className="flex items-center justify-center gap-2 text-[11px] text-subtle-foreground"
            >
              <ShieldCheck className="size-3 text-subtle-foreground" aria-hidden />
              {feature}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
