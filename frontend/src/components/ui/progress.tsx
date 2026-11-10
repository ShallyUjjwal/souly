import * as React from "react";

import { cn } from "@/lib/utils";

/**
 * Thin determinate progress bar. `value` is 0–100; the label is announced to
 * assistive technology instead of relying on colour alone.
 */
export function Progress({
  value,
  label,
  className,
}: {
  value: number;
  label: string;
  className?: string;
}) {
  const clamped = Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));
  return (
    <div
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(clamped)}
      aria-label={label}
      className={cn("h-1 w-full overflow-hidden rounded-full bg-surface-muted", className)}
    >
      <div
        className="h-full rounded-full bg-accent transition-[width] duration-[var(--duration-standard)]"
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}
