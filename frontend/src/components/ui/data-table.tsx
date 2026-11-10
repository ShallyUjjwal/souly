"use client";

import * as React from "react";
import { AlertTriangle, ChevronLeft, ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatResultValue, formatInteger } from "@/lib/format";
import type { ResultColumn } from "@/lib/types";
import { Skeleton } from "./skeleton";

export interface DataTableProps {
  /** Explicit columns/rows (query-result shape). */
  columns?: ResultColumn[];
  rows?: Record<string, string | number | boolean | null>[];
  /** Simple string-columns mode (dataset preview). */
  preview?: { columns: string[]; rows: (string | number | null)[][] };
  loading?: boolean;
  emptyMessage?: string;
  caption?: string;
  /** Shown when the backend reports a truncated result. */
  truncated?: boolean;
  className?: string;
}

/**
 * Result table used for analysis results and dataset previews.
 * Scrolls horizontally on narrow screens rather than crushing columns.
 */
export function DataTable({
  columns,
  rows,
  preview,
  loading,
  emptyMessage = "No matching records were found.",
  caption,
  truncated,
  className,
}: DataTableProps) {
  const numericColumns = React.useMemo(
    () =>
      new Set(
        (columns ?? [])
          .filter((c) => c.type === "numeric")
          .map((c) => c.name),
      ),
    [columns],
  );

  const body = React.useMemo(() => {
    if (preview || !columns || !rows) return null;
    return rows.map((row, i) => (
      <tr key={i} className="border-b border-border/60 last:border-0">
        {columns.map((col) => (
          <td
            key={col.name}
            className={cn(
              "whitespace-nowrap px-3 py-2 text-sm",
              numericColumns.has(col.name) && "text-right tabular-nums",
            )}
          >
            {formatResultValue(row[col.name] ?? null, col)}
          </td>
        ))}
      </tr>
    ));
  }, [columns, rows, numericColumns, preview]);

  if (loading) {
    return (
      <div className="space-y-2" role="status" aria-label="Loading table">
        <Skeleton className="h-8 w-full" />
        <Skeleton className="h-8 w-full" />
        <Skeleton className="h-8 w-full" />
        <Skeleton className="h-8 w-2/3" />
      </div>
      );
  }

  const hasData =
    preview ? preview.columns.length > 0 : Boolean(columns && rows && rows.length > 0);

  if (!hasData) {
    return (
      <div className="rounded-lg border border-dashed border-border bg-surface-muted/40 px-4 py-10 text-center text-sm text-muted-foreground">
        {emptyMessage}
      </div>
    );
  }

  return (
    <div className={cn("overflow-hidden rounded-lg border border-border bg-surface", className)}>
      {truncated ? (
        <div className="flex items-center gap-2 border-b border-border bg-warning-muted px-3 py-2 text-xs text-warning">
          <AlertTriangle className="size-3.5 shrink-0" aria-hidden />
          Showing the first {formatInteger(rows?.length ?? preview?.rows.length ?? 0)} of a larger result.
        </div>
      ) : null}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-border bg-surface-muted/60">
              {preview
                ? preview.columns.map((name) => (
                    <th
                      key={name}
                      scope="col"
                      className="whitespace-nowrap px-3 py-2 text-left text-xs font-semibold uppercase tracking-wide text-muted-foreground"
                    >
                      {name}
                    </th>
                  ))
                : columns!.map((col) => (
                    <th
                      key={col.name}
                      scope="col"
                      className={cn(
                        "whitespace-nowrap px-3 py-2 text-left text-xs font-semibold uppercase tracking-wide text-muted-foreground",
                        numericColumns.has(col.name) && "text-right",
                      )}
                    >
                      {col.name}
                    </th>
                  ))}
            </tr>
          </thead>
          <tbody>
            {preview
              ? preview.rows.map((row, i) => (
                  <tr key={i} className="border-b border-border/60 last:border-0">
                    {row.map((cell, j) => (
                      <td key={j} className="whitespace-nowrap px-3 py-2 text-sm">
                        {cell === null ? "—" : String(cell)}
                      </td>
                    ))}
                  </tr>
                ))
              : body}
          </tbody>
        </table>
      </div>
      {/* Pagination placeholder — wired to real paging in Phase 2. */}
      {caption ? (
        <div className="flex items-center justify-between border-t border-border bg-surface-muted/40 px-3 py-2 text-xs text-muted-foreground">
          <span>{caption}</span>
          <div className="flex items-center gap-1">
            <button
              type="button"
              className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40"
              disabled
              aria-label="Previous page"
            >
              <ChevronLeft className="size-4" aria-hidden />
            </button>
            <button
              type="button"
              className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground disabled:cursor-not-allowed disabled:opacity-40"
              disabled
              aria-label="Next page"
            >
              <ChevronRight className="size-4" aria-hidden />
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
