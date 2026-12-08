"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowUpRight, Database, Upload } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { Dataset, DatasetStatus } from "@/lib/types";
import { countLabel, formatCompact, formatDate } from "@/lib/format";
import {
  DatasetStatusBadge,
  UploadDatasetButton,
} from "@/components/datasets/dataset-components";
import { PageHeader } from "@/components/ui/page-header";
import { SearchInput } from "@/components/ui/search-input";
import { Select } from "@/components/ui/select";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";

type SortKey = "newest" | "oldest" | "name" | "rows";

const SORT_LABELS: Record<SortKey, string> = {
  newest: "Newest first",
  oldest: "Oldest first",
  name: "Name (A–Z)",
  rows: "Most rows",
};

const STATUS_FILTERS: { value: "all" | DatasetStatus; label: string }[] = [
  { value: "all", label: "All statuses" },
  { value: "ready", label: "Ready" },
  { value: "processing", label: "Processing" },
  { value: "failed", label: "Failed" },
];

export default function DatasetsPage() {
  const router = useRouter();
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadToken, setReloadToken] = React.useState(0);
  const [query, setQuery] = React.useState("");
  const [status, setStatus] = React.useState<"all" | DatasetStatus>("all");
  const [sort, setSort] = React.useState<SortKey>("newest");

  React.useEffect(() => {
    let alive = true;
    setDatasets(null);
    setError(null);
    api
      .listDatasets()
      .then((d) => {
        if (alive) setDatasets(d);
      })
      .catch((e: unknown) => {
        if (!alive) return;
        if (e instanceof ApiError) {
          setError(
            e.status === 401
              ? "Your session expired. Sign in again to load your datasets."
              : e.friendlyMessage,
          );
        } else {
          setError("We couldn't load your datasets. Please try again.");
        }
      });
    return () => {
      alive = false;
    };
  }, [reloadToken]);

  const visible = React.useMemo(() => {
    const needle = query.trim().toLowerCase();
    const list = (datasets ?? []).filter((dataset) => {
      if (status !== "all" && dataset.status !== status) return false;
      if (!needle) return true;
      return (
        dataset.name.toLowerCase().includes(needle) ||
        dataset.original_filename.toLowerCase().includes(needle)
      );
    });
    return [...list].sort((a, b) => {
      switch (sort) {
        case "oldest":
          return new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
        case "name":
          return a.name.localeCompare(b.name);
        case "rows":
          return b.row_count - a.row_count;
        default:
          return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
      }
    });
  }, [datasets, query, status, sort]);

  const filtered = query.trim().length > 0 || status !== "all";

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Data"
        title="Datasets"
        description="Upload and manage the data Souly analyzes. Every analysis is scoped to one dataset, and every number is verified against it."
        actions={
          <UploadDatasetButton
            onUploaded={(created) => router.push(`/datasets/${created.id}/schema`)}
            onImported={() => setReloadToken((token) => token + 1)}
          />
        }
      />

      {error ? (
        <ErrorState
          className="mt-8"
          title="Datasets couldn't be loaded"
          description={error}
          onRetry={() => setReloadToken((token) => token + 1)}
        />
      ) : datasets === null ? (
        <LoadingState className="mt-8" label="Loading datasets" rows={5} />
      ) : datasets.length === 0 ? (
        <EmptyState
          className="mt-8"
          icon={<Upload aria-hidden />}
          title="No datasets yet"
          description="Upload a CSV or Excel file to start analyzing your business data. Souly profiles it as soon as it lands."
          action={
            <UploadDatasetButton
              onUploaded={(created) => router.push(`/datasets/${created.id}/schema`)}
              onImported={() => setReloadToken((token) => token + 1)}
            />
          }
        />
      ) : (
        <>
          <div className="mt-8 flex flex-col gap-3 border-b border-border pb-5 sm:flex-row sm:items-center">
            <SearchInput
              className="w-full sm:max-w-xs"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search datasets…"
              aria-label="Search datasets by name or file"
            />
            <div className="flex items-center gap-2">
              <Select
                aria-label="Filter by profiling status"
                value={status}
                onChange={(event) =>
                  setStatus(event.target.value as "all" | DatasetStatus)
                }
                wrapperClassName="min-w-36"
              >
                {STATUS_FILTERS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
              <Select
                aria-label="Sort datasets"
                value={sort}
                onChange={(event) => setSort(event.target.value as SortKey)}
                wrapperClassName="min-w-40"
              >
                {(Object.keys(SORT_LABELS) as SortKey[]).map((key) => (
                  <option key={key} value={key}>
                    {SORT_LABELS[key]}
                  </option>
                ))}
              </Select>
            </div>
            <p className="text-xs text-subtle-foreground sm:ml-auto" aria-live="polite">
              {visible.length} of {datasets.length}
            </p>
          </div>

          {visible.length === 0 ? (
            <EmptyState
              className="mt-8"
              icon={<Database aria-hidden />}
              title="No datasets match these filters"
              description="Try a different search term, or reset the filters to see everything."
              action={
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setQuery("");
                    setStatus("all");
                  }}
                >
                  Clear filters
                </Button>
              }
            />
          ) : (
            <>
              {/* Table — laptop and up */}
              <div className="mt-6 hidden overflow-hidden rounded-panel border border-border bg-surface shadow-panel md:block">
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-sm">
                    <caption className="sr-only">
                      Datasets, with status, size and upload date
                    </caption>
                    <thead>
                      <tr className="border-b border-border bg-surface-muted/60 text-left">
                        {["Dataset", "Status", "Rows", "Columns", "Uploaded", ""].map(
                          (heading, index) => (
                            <th
                              key={heading || index}
                              scope="col"
                              className={
                                index === 0
                                  ? "px-5 py-2.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground"
                                  : "px-4 py-2.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground"
                              }
                            >
                              {index === 5 ? <span className="sr-only">Actions</span> : heading}
                            </th>
                          ),
                        )}
                      </tr>
                    </thead>
                    <tbody>
                      {visible.map((dataset) => (
                        <tr
                          key={dataset.id}
                          className="group border-b border-border/60 last:border-0 transition-colors hover:bg-surface-muted/40"
                        >
                          <td className="max-w-[22rem] px-5 py-3">
                            <Link
                              href={`/datasets/${dataset.id}`}
                              className="block min-w-0 rounded-sm"
                            >
                              <span className="block break-words text-[13px] font-medium text-foreground group-hover:text-accent">
                                {dataset.name}
                              </span>
                              <span className="mt-0.5 block truncate font-mono text-[11px] text-subtle-foreground">
                                {dataset.original_filename}
                              </span>
                              {dataset.sheet_name ? (
                                <span className="mt-0.5 block text-[11px] text-subtle-foreground">
                                  Worksheet “{dataset.sheet_name}”
                                </span>
                              ) : null}
                            </Link>
                          </td>
                          <td className="px-4 py-3">
                            <DatasetStatusBadge status={dataset.status} />
                          </td>
                          <td className="px-4 py-3 text-[13px] tabular-nums text-muted-foreground">
                            {formatCompact(dataset.row_count)}
                          </td>
                          <td className="px-4 py-3 text-[13px] tabular-nums text-muted-foreground">
                            {formatCompact(dataset.column_count)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 text-[13px] text-muted-foreground">
                            {formatDate(dataset.created_at)}
                          </td>
                          <td className="px-4 py-3 text-right">
                            <Link
                              href={`/datasets/${dataset.id}`}
                              className="inline-flex items-center gap-1 rounded-sm text-xs font-medium text-accent opacity-0 transition-opacity hover:underline focus-visible:opacity-100 group-hover:opacity-100"
                            >
                              Open
                              <ArrowUpRight className="size-3" aria-hidden />
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Cards — small screens */}
              <ul className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-2 md:hidden">
                {visible.map((dataset) => (
                  <li key={dataset.id}>
                    <Card className="h-full">
                      <Link href={`/datasets/${dataset.id}`} className="block p-4">
                        <div className="flex items-start justify-between gap-3">
                          <p className="min-w-0 break-words text-[13px] font-medium">
                            {dataset.name}
                          </p>
                          <DatasetStatusBadge status={dataset.status} />
                        </div>
                        <p className="mt-1 truncate font-mono text-[11px] text-subtle-foreground">
                          {dataset.original_filename}
                        </p>
                        {dataset.sheet_name ? (
                          <p className="mt-0.5 truncate text-[11px] text-subtle-foreground">
                            Worksheet “{dataset.sheet_name}”
                          </p>
                        ) : null}
                        <dl className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                          <div>
                            <dt className="sr-only">Rows</dt>
                            <dd className="tabular-nums">
                              {countLabel(dataset.row_count, "row", "rows", formatCompact)}
                            </dd>
                          </div>
                          <div>
                            <dt className="sr-only">Columns</dt>
                            <dd className="tabular-nums">
                              {countLabel(dataset.column_count, "column")}
                            </dd>
                          </div>
                          <div>
                            <dt className="sr-only">Uploaded</dt>
                            <dd>{formatDate(dataset.created_at)}</dd>
                          </div>
                        </dl>
                      </Link>
                    </Card>
                  </li>
                ))}
              </ul>
            </>
          )}

          {filtered ? (
            <p className="mt-4 text-xs text-subtle-foreground">
              Showing a filtered view of your datasets.
            </p>
          ) : null}
        </>
      )}
    </div>
  );
}
