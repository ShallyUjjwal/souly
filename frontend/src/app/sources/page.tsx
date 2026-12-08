"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowUpRight, Database, FileSpreadsheet, Plus } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { Dataset } from "@/lib/types";
import { formatCompact, formatDate } from "@/lib/format";
import { UploadDatasetButton } from "@/components/datasets/dataset-components";
import { PageHeader } from "@/components/ui/page-header";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";

export default function SourcesPage() {
  const router = useRouter();
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [retry, setRetry] = React.useState(0);

  React.useEffect(() => {
    let alive = true;
    api
      .listDatasets()
      .then((list) => alive && setDatasets(list))
      .catch((caught) => {
        if (alive) {
          setError(
            caught instanceof ApiError
              ? caught.friendlyMessage
              : "Sources could not be loaded.",
          );
        }
      });
    return () => {
      alive = false;
    };
  }, [retry]);

  const ready = (datasets ?? []).filter((dataset) => dataset.status === "ready");

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Data engineering"
        title="Sources"
        description="Every source is a dataset whose original file, processed table and final schema are linked. No source is silently replaced."
        actions={
          <UploadDatasetButton onUploaded={(dataset) => router.push(`/datasets/${dataset.id}/schema`)} />
        }
      />

      {error ? (
        <ErrorState className="mt-8" description={error} onRetry={() => setRetry((value) => value + 1)} />
      ) : datasets === null ? (
        <LoadingState className="mt-8" label="Loading sources" rows={4} />
      ) : datasets.length === 0 ? (
        <EmptyState
          className="mt-8"
          icon={<Database aria-hidden />}
          title="No sources yet"
          description="Upload a CSV or Excel file to create the first source. Souly retains the original values for schema validation."
          action={<UploadDatasetButton onUploaded={(dataset) => router.push(`/datasets/${dataset.id}/schema`)} />}
        />
      ) : (
        <>
          <div className="mt-8 grid gap-3 sm:grid-cols-3">
            {[
              { label: "Sources", value: datasets.length },
              { label: "Ready", value: ready.length },
              { label: "Rows available", value: ready.reduce((sum, item) => sum + item.row_count, 0) },
            ].map((metric) => (
              <Card key={metric.label} className="p-4">
                <p className="text-[10px] font-medium uppercase tracking-[0.1em] text-subtle-foreground">{metric.label}</p>
                <p className="mt-2 text-2xl font-semibold tabular-nums">
                  {typeof metric.value === "number" ? formatCompact(metric.value) : metric.value}
                </p>
              </Card>
            ))}
          </div>

          <div className="mt-5 overflow-hidden rounded-panel border border-border bg-surface">
            <table className="w-full border-collapse text-sm">
              <caption className="sr-only">Dataset sources</caption>
              <thead>
                <tr className="border-b border-border bg-surface-muted/60 text-left">
                  {["Source", "Type", "Rows", "Status", "Added", ""].map((heading) => (
                    <th key={heading} scope="col" className="whitespace-nowrap px-4 py-2.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                      {heading || <span className="sr-only">Open</span>}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {datasets.map((dataset) => (
                  <tr key={dataset.id} className="group border-b border-border/60 last:border-0 hover:bg-surface-muted/40">
                    <td className="max-w-96 px-4 py-3">
                      <Link href={`/datasets/${dataset.id}`} className="flex min-w-0 items-center gap-2.5">
                        <FileSpreadsheet className="size-4 shrink-0 text-subtle-foreground" aria-hidden />
                        <span className="min-w-0">
                          <span className="block truncate text-[13px] font-medium group-hover:text-accent">{dataset.name}</span>
                          <span className="mt-0.5 block truncate font-mono text-[10px] text-subtle-foreground">{dataset.original_filename}</span>
                        </span>
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-xs uppercase text-muted-foreground">{dataset.source_type}</td>
                    <td className="px-4 py-3 text-xs tabular-nums text-muted-foreground">{formatCompact(dataset.row_count)}</td>
                    <td className="px-4 py-3 text-xs capitalize text-muted-foreground">{dataset.status}</td>
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-muted-foreground">{formatDate(dataset.created_at)}</td>
                    <td className="px-4 py-3 text-right">
                      <Link href={`/datasets/${dataset.id}`} className="inline-flex text-xs text-accent hover:underline">
                        Open <ArrowUpRight className="ml-0.5 size-3" aria-hidden />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-4 flex items-center justify-between">
            <p className="text-[11px] text-subtle-foreground">
              A source is created by the upload pipeline. Custom external connectors are not configured.
            </p>
            <Link href="/datasets">
              <Button variant="ghost" size="sm"><Plus className="size-3.5" aria-hidden /> Manage data</Button>
            </Link>
          </div>
        </>
      )}
    </div>
  );
}
