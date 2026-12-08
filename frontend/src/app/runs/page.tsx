"use client";

import * as React from "react";
import Link from "next/link";
import { History, RefreshCw } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { Dataset } from "@/lib/types";
import { formatCompact, formatDate } from "@/lib/format";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";
import { StatusBadge, type StatusTone } from "@/components/ui/status-badge";

function tone(status: string): StatusTone {
  if (status === "ready") return "verified";
  if (status === "processing") return "processing";
  return "failed";
}

export default function RunsPage() {
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [retry, setRetry] = React.useState(0);

  React.useEffect(() => {
    let alive = true;
    api
      .listDatasets()
      .then((list) => {
        if (!alive) return;
        setDatasets(
          [...list].sort(
            (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
          ),
        );
      })
      .catch((caught) => {
        if (alive) setError(caught instanceof ApiError ? caught.friendlyMessage : "Runs could not be loaded.");
      });
    return () => {
      alive = false;
    };
  }, [retry]);

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Data engineering"
        title="Runs"
        description="Ingestion runs recorded by dataset creation. A run becomes visible as soon as its source is staged."
        actions={
          <Button variant="outline" onClick={() => setRetry((value) => value + 1)}>
            <RefreshCw className="size-3.5" aria-hidden /> Refresh
          </Button>
        }
      />

      {error ? (
        <ErrorState className="mt-8" description={error} onRetry={() => setRetry((value) => value + 1)} />
      ) : datasets === null ? (
        <LoadingState className="mt-8" label="Loading runs" rows={5} />
      ) : datasets.length === 0 ? (
        <EmptyState
          className="mt-8"
          icon={<History aria-hidden />}
          title="No ingestion runs yet"
          description="Runs appear after the first upload. Souly does not invent run history."
          action={<Link href="/datasets"><Button>Upload data</Button></Link>}
        />
      ) : (
        <div className="mt-8 overflow-hidden rounded-panel border border-border bg-surface">
          <table className="w-full border-collapse text-sm">
            <caption className="sr-only">Dataset ingestion runs</caption>
            <thead>
              <tr className="border-b border-border bg-surface-muted/60 text-left">
                {["Run", "Source", "Stage", "Rows", "Started", "Updated", ""].map((heading) => (
                  <th key={heading} scope="col" className="whitespace-nowrap px-4 py-2.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                    {heading || <span className="sr-only">Open</span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {datasets.map((dataset) => (
                <tr key={dataset.id} className="border-b border-border/60 last:border-0 hover:bg-surface-muted/40">
                  <td className="px-4 py-3 font-mono text-[11px] text-subtle-foreground">{dataset.id.slice(0, 8)}</td>
                  <td className="max-w-72 px-4 py-3">
                    <Link href={`/datasets/${dataset.id}`} className="block truncate text-[13px] font-medium hover:text-accent">{dataset.name}</Link>
                    <span className="block truncate font-mono text-[10px] text-subtle-foreground">{dataset.original_filename}</span>
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={tone(dataset.status)} label={dataset.status === "ready" ? "Complete" : dataset.status === "processing" ? "Processing" : "Failed"} />
                  </td>
                  <td className="px-4 py-3 text-xs tabular-nums text-muted-foreground">{formatCompact(dataset.row_count)}</td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs text-muted-foreground">{formatDate(dataset.created_at)}</td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs text-muted-foreground">{formatDate(dataset.updated_at)}</td>
                  <td className="px-4 py-3 text-right">
                    <Link href={dataset.status === "ready" ? `/datasets/${dataset.id}` : `/datasets/${dataset.id}/schema`} className="text-xs text-accent hover:underline">
                      {dataset.status === "ready" ? "Open" : "Inspect"}
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-4 text-[11px] leading-5 text-subtle-foreground">
        The backend exposes dataset status rather than a separate run-log endpoint. This view deliberately mirrors that data one-to-one.
      </p>
    </div>
  );
}
