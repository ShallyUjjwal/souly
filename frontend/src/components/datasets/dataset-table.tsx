"use client";

import * as React from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Columns3,
  Loader2,
  Search,
} from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { DatasetColumn, DatasetPreviewResponse } from "@/lib/types";
import { formatCompact, formatInteger } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 25;

const TYPE_DOT: Record<string, string> = {
  integer: "bg-info",
  bigint: "bg-info",
  float: "bg-success",
  decimal: "bg-success",
  numeric: "bg-success",
  boolean: "bg-warning",
  date: "bg-accent",
  timestamp: "bg-accent",
  datetime: "bg-accent",
  string: "bg-subtle-foreground",
  text: "bg-subtle-foreground",
};

function cellText(value: string | number | boolean | null): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "true" : "false";
  return String(value);
}

export function DatasetTable({
  datasetId,
  columns,
}: {
  datasetId: string;
  columns: DatasetColumn[];
}) {
  const [data, setData] = React.useState<DatasetPreviewResponse | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [offset, setOffset] = React.useState(0);
  const [searchInput, setSearchInput] = React.useState("");
  const [search, setSearch] = React.useState("");
  const [sortBy, setSortBy] = React.useState<string | null>(null);
  const [sortDir, setSortDir] = React.useState<"asc" | "desc">("asc");
  const [hidden, setHidden] = React.useState<Set<string>>(new Set());
  const [reloadKey, setReloadKey] = React.useState(0);
  const requestId = React.useRef(0);

  React.useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearch(searchInput.trim());
      setOffset(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  React.useEffect(() => {
    const id = ++requestId.current;
    setLoading(true);
    setError(null);
    api
      .getDatasetGrid(datasetId, {
        limit: PAGE_SIZE,
        offset,
        search,
        sortBy: sortBy ?? undefined,
        sortDir,
      })
      .then((response) => {
        if (requestId.current === id) setData(response);
      })
      .catch((caught) => {
        if (requestId.current !== id) return;
        setError(
          caught instanceof ApiError
            ? caught.friendlyMessage
            : "The dataset table could not be loaded.",
        );
      })
      .finally(() => {
        if (requestId.current === id) setLoading(false);
      });
  }, [datasetId, offset, reloadKey, search, sortBy, sortDir]);

  function sort(column: string) {
    if (sortBy === column) {
      setSortDir((current) => (current === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(column);
      setSortDir("asc");
    }
    setOffset(0);
  }

  const visibleColumns = columns.filter((column) => !hidden.has(column.name));
  const displayColumns = data?.columns ?? [];

  return (
    <section aria-label="Dataset table" className="space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative w-full sm:max-w-sm">
          <Search
            className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-subtle-foreground"
            aria-hidden
          />
          <Input
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            placeholder="Search this dataset…"
            aria-label="Search dataset rows"
            className="h-8 pl-8 text-xs"
          />
        </div>
        <div className="flex items-center gap-2">
          <p className="text-[11px] text-subtle-foreground" aria-live="polite">
            {data
              ? search
                ? `${formatInteger(data.pagination.total_rows)} matching rows`
                : `${formatCompact(data.pagination.total_rows)} rows`
              : "Loading rows"}
          </p>
          <details className="relative">
            <summary className="flex h-8 cursor-pointer list-none items-center gap-1.5 rounded-control border border-border bg-surface px-2.5 text-xs text-muted-foreground hover:border-border-strong [&::-webkit-details-marker]:hidden">
              <Columns3 className="size-3.5" aria-hidden />
              Columns
              {hidden.size > 0 ? (
                <span className="rounded-full bg-surface-muted px-1.5 text-[10px]">{hidden.size} hidden</span>
              ) : null}
              <ChevronDown className="size-3" aria-hidden />
            </summary>
            <div className="absolute right-0 z-20 mt-1 max-h-72 w-56 overflow-y-auto rounded-panel border border-border bg-surface p-1.5 shadow-menu">
              {columns.map((column) => (
                <label
                  key={column.name}
                  className="flex cursor-pointer items-center gap-2 rounded-control px-2 py-1.5 text-xs hover:bg-surface-muted"
                >
                  <input
                    type="checkbox"
                    checked={!hidden.has(column.name)}
                    onChange={(event) => {
                      setHidden((current) => {
                        const next = new Set(current);
                        if (event.target.checked) next.delete(column.name);
                        else next.add(column.name);
                        return next;
                      });
                    }}
                    className="size-3.5 accent-[var(--accent)]"
                  />
                  <span className="min-w-0 flex-1 truncate font-mono text-[11px]">{column.name}</span>
                  <span className="text-[9px] uppercase text-subtle-foreground">{column.type}</span>
                </label>
              ))}
            </div>
          </details>
        </div>
      </div>

      {error ? (
        <ErrorState
          description={error}
          onRetry={() => setReloadKey((key) => key + 1)}
        />
      ) : loading && !data ? (
        <Skeleton className="h-80 w-full rounded-panel" />
      ) : !data || data.pagination.returned === 0 ? (
        <EmptyState
          compact
          title={search ? "No matching rows" : "This dataset has no rows"}
          description={
            search
              ? "Try a different search term. Search compares the text value of every visible column."
              : "The table is empty, so there is nothing to preview."
          }
          action={
            search ? (
              <Button variant="outline" size="sm" onClick={() => setSearchInput("")}>
                Clear search
              </Button>
            ) : undefined
          }
        />
      ) : (
        <div className="overflow-hidden rounded-panel border border-border bg-surface shadow-panel">
          <div className="max-h-[65dvh] overflow-auto">
            <table className="w-full border-collapse text-xs">
              <caption className="sr-only">
                Dataset rows with search, sorting and column visibility
              </caption>
              <thead className="sticky top-0 z-10 bg-surface-muted">
                <tr className="border-b border-border text-left">
                  {visibleColumns.map((column) => {
                    const active = sortBy === column.name;
                    return (
                      <th
                        key={column.name}
                        scope="col"
                        aria-sort={active ? (sortDir === "asc" ? "ascending" : "descending") : "none"}
                        className="whitespace-nowrap px-3 py-2 font-medium"
                      >
                        <button
                          type="button"
                          onClick={() => sort(column.name)}
                          className="group inline-flex items-center gap-1.5 text-[10px] uppercase tracking-[0.06em] text-muted-foreground hover:text-foreground"
                        >
                          <span
                            className={cn("size-1.5 rounded-full", TYPE_DOT[column.type] ?? "bg-subtle-foreground")}
                            title={column.type}
                            aria-hidden
                          />
                          <span className="font-mono normal-case tracking-normal text-foreground">{column.name}</span>
                          {active ? (
                            sortDir === "asc" ? <ArrowUp className="size-3" aria-hidden /> : <ArrowDown className="size-3" aria-hidden />
                          ) : (
                            <ArrowUpDown className="size-3 opacity-0 transition-opacity group-hover:opacity-60" aria-hidden />
                          )}
                        </button>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row, rowIndex) => (
                  <tr key={offset + rowIndex} className="border-b border-border/60 last:border-0 hover:bg-surface-muted/40">
                    {displayColumns.map((name, columnIndex) => {
                      if (hidden.has(name)) return null;
                      const value = row[columnIndex];
                      return (
                        <td
                          key={name}
                          className={cn(
                            "max-w-[22rem] whitespace-nowrap px-3 py-1.5 text-muted-foreground",
                            typeof value === "number" && "text-right tabular-nums",
                          )}
                          title={cellText(value)}
                        >
                          <span className={cn("block max-w-[22rem] truncate", value === null && "text-subtle-foreground")}>
                            {cellText(value)}
                          </span>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border bg-surface-raised px-3 py-2">
            <p className="flex items-center gap-1.5 text-[10px] text-subtle-foreground">
              {loading ? <Loader2 className="size-3 animate-spin" aria-hidden /> : null}
              {offset + 1}–{offset + data.pagination.returned} of {formatInteger(data.pagination.total_rows)}
              {search ? " matching" : ""}
            </p>
            <div className="flex items-center gap-1">
              <Button
                variant="outline"
                size="sm"
                disabled={offset === 0 || loading}
                onClick={() => setOffset((current) => Math.max(0, current - PAGE_SIZE))}
              >
                <ChevronLeft aria-hidden /> Previous
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={!data.pagination.has_more || loading}
                onClick={() => setOffset((current) => current + PAGE_SIZE)}
              >
                Next <ChevronRight aria-hidden />
              </Button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
