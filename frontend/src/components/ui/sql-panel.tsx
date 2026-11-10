"use client";

import * as React from "react";
import { Check, Copy, ShieldCheck } from "lucide-react";

import { cn } from "@/lib/utils";
import { Button } from "./button";

export function SQLPanel({
  sql,
  validated = true,
  className,
  title = "Validated SQL",
}: {
  sql: string;
  validated?: boolean;
  className?: string;
  title?: string;
}) {
  const [copied, setCopied] = React.useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(sql);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard permissions can be unavailable; the SQL remains selectable.
    }
  }

  return (
    <section
      className={cn(
        "overflow-hidden rounded-panel border border-border bg-surface",
        className,
      )}
      aria-label={title}
    >
      <div className="flex items-center justify-between gap-3 border-b border-border bg-surface-raised px-3.5 py-2">
        <span className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
          {validated ? (
            <ShieldCheck className="size-3.5 text-success" aria-hidden />
          ) : null}
          {title}
        </span>
        <Button variant="ghost" size="sm" onClick={() => void copy()}>
          {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
      <pre className="max-h-80 overflow-auto bg-[var(--surface-raised)] p-3.5 font-mono text-xs leading-6 text-foreground">
        <code>{sql}</code>
      </pre>
    </section>
  );
}
