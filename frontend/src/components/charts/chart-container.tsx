"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export interface ChartContainerProps {
  title?: string;
  /** Human-readable description of what the chart shows (for a11y). */
  description?: string;
  /** Source attribution, e.g. dataset name. */
  source?: string;
  children: React.ReactNode;
  className?: string;
  minHeight?: number;
}

/**
 * Shared chart frame: title, optional description, fixed responsive height
 * (Recharts needs a sized parent), and source attribution. Charts themselves
 * stay width-responsive via ResponsiveContainer.
 */
export function ChartContainer({
  title,
  description,
  source,
  children,
  className,
  minHeight = 280,
}: ChartContainerProps) {
  return (
    <figure className={cn("rounded-xl border border-border bg-surface p-5", className)}>
      {title ? (
        <figcaption className="mb-1 text-sm font-semibold tracking-tight">
          {title}
        </figcaption>
      ) : null}
      {description ? (
        <p className="mb-3 text-xs text-muted-foreground">{description}</p>
      ) : null}
      <div style={{ width: "100%", height: minHeight }} role="img" aria-label={description ?? title}>
        {children}
      </div>
      {source ? (
        <p className="mt-3 text-xs text-subtle-foreground">Source: {source}</p>
      ) : null}
    </figure>
  );
}
