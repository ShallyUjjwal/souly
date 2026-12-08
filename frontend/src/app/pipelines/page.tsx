"use client";

import * as React from "react";
import Link from "next/link";
import { GitBranch, History } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { Dataset } from "@/lib/types";
import { formatCompact, formatRelativeDate } from "@/lib/format";
import { PageHeader } from "@/components/ui/page-header";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";

export default function PipelinesPage() {
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [retry, setRetry] = React.useState(0);

  React.useEffect(() => {
    let alive = true;
    api
      .listDatasets()
      .then((list) => alive && setDatasets(list))
      .catch((caught) => {
        if (alive) setError(caught instanceof ApiError ? caught.friendlyMessage : "Pipelines could not be loaded.");
      });
    return () => {
      alive = false;
    };
  }, [retry]);

  const ready = (datasets ?? []).filter((dataset) => dataset.status === "ready").length;
  const processing = (datasets ?? []).filter((dataset) => dataset.status === "processing").length;
  const failed = (datasets ?? []).filter((dataset) => dataset.status === "failed").length;

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Data engineering"
        title="Pipelines"
        description="Souly's built-in ingestion pipeline stages each upload, preserves the original values, builds the final typed table and profiles it."
        actions={
          <Link href="/runs">
            <Button variant="outline"><History className="size-3.5" aria-hidden /> View runs</Button>
          </Link>
        }
      />

      {error ? (
        <ErrorState className="mt-8" description={error} onRetry={() => setRetry((value) => value + 1)} />
      ) : datasets === null ? (
        <LoadingState className="mt-8" label="Loading pipelines" rows={4} />
      ) : datasets.length === 0 ? (
        <EmptyState
          className="mt-8"
          icon={<GitBranch aria-hidden />}
          title="No ingestion pipelines yet"
          description="Upload a dataset to create a source, its ingestion pipeline and its first run."
          action={<Link href="/datasets"><Button>Upload data</Button></Link>}
        />
      ) : (
        <>
          <div className="mt-8 grid gap-3 sm:grid-cols-3">
            {[
              { label: "Healthy", value: ready, tone: "text-success" },
              { label: "Processing", value: processing, tone: "text-info" },
              { label: "Failed", value: failed, tone: failed > 0 ? "text-destructive" : "text-muted-foreground" },
            ].map((metric) => (
              <Card key={metric.label} className="p-4">
                <p className="text-[10px] font-medium uppercase tracking-[0.1em] text-subtle-foreground">{metric.label}</p>
                <p className={`mt-2 text-2xl font-semibold tabular-nums ${metric.tone}`}>{metric.value}</p>
              </Card>
            ))}
          </div>

          <Card className="mt-5 overflow-hidden">
            <div className="border-b border-border px-5 py-4">
              <h2 className="text-card font-semibold">Dataset ingestion</h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                One built-in pipeline per source. Status comes directly from the dataset record.
              </p>
            </div>
            <ul className="divide-y divide-border">
              {datasets.map((dataset) => (
                <li key={dataset.id} className="flex flex-wrap items-center gap-3 px-5 py-3.5">
                  <span className={`size-2 rounded-full ${dataset.status === "ready" ? "bg-success" : dataset.status === "processing" ? "bg-info" : "bg-destructive"}`} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <Link href={`/datasets/${dataset.id}`} className="truncate text-[13px] font-medium hover:text-accent">{dataset.name}</Link>
                    <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
                      {dataset.status === "ready"
                        ? `Typed table and profile ready · ${formatCompact(dataset.row_count)} rows`
                        : dataset.status === "processing"
                          ? "Parsing, schema detection and profiling"
                          : "Ingestion failed — upload a corrected source"}
                    </p>
                  </div>
                  <span className="text-[11px] capitalize text-muted-foreground">{dataset.status}</span>
                  <span className="text-[11px] text-subtle-foreground">Updated {formatRelativeDate(dataset.updated_at)}</span>
                  <Link href={`/datasets/${dataset.id}/schema`} className="text-[11px] text-accent hover:underline">Schema</Link>
                </li>
              ))}
            </ul>
          </Card>

          <p className="mt-4 text-[11px] leading-5 text-subtle-foreground">
            Custom pipeline definitions, scheduling and retry workers are not exposed yet. Runs are created by uploads and processed by the backend ingestion service.
          </p>
        </>
      )}
    </div>
  );
}
