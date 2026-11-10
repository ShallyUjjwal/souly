import Link from "next/link";
import { ChevronRight, Database } from "lucide-react";

import type { Dataset } from "@/lib/types";
import { formatCompact, formatRelativeDate } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { DatasetStatusBadge } from "@/components/datasets/dataset-components";
import { EmptyState } from "@/components/ui/feedback";

function fileType(name: string): string {
  const extension = name.split(".").pop();
  return extension ? extension.toUpperCase() : "DATA";
}

export function RecentDatasets({ datasets }: { datasets: Dataset[] }) {
  if (datasets.length === 0) {
    return (
      <EmptyState
        compact
        icon={<Database aria-hidden />}
        title="No datasets yet"
        description="Upload a CSV or Excel file to create your first verified data source."
        action={
          <Link
            href="/datasets"
            className="text-xs font-medium text-accent hover:underline"
          >
            Go to datasets
          </Link>
        }
        className="m-5"
      />
    );
  }

  return (
    <ul className="divide-y divide-border">
      {datasets.map((dataset) => (
        <li key={dataset.id}>
          <Link
            href={`/datasets/${dataset.id}`}
            className="group grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 px-5 py-3.5 transition-colors hover:bg-surface-muted/60 md:grid-cols-[minmax(0,1.6fr)_72px_minmax(0,1fr)_90px_auto]"
          >
            <div className="flex min-w-0 items-center gap-3">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-md border border-border bg-surface-raised text-subtle-foreground">
                <Database className="size-3.5" aria-hidden />
              </span>
              <div className="min-w-0">
                <p className="truncate text-[13px] font-medium text-foreground group-hover:text-accent">
                  {dataset.name}
                </p>
                <p className="mt-0.5 truncate text-[11px] text-subtle-foreground">
                  {dataset.original_filename}
                </p>
              </div>
            </div>

            <div className="hidden md:block">
              <Badge variant="outline" className="font-mono text-[10px]">
                {fileType(dataset.original_filename)}
              </Badge>
            </div>

            <p className="hidden text-xs tabular-nums text-muted-foreground md:block">
              {formatCompact(dataset.row_count)} rows · {dataset.column_count} cols
            </p>

            <p className="hidden text-xs text-muted-foreground md:block">
              {formatRelativeDate(dataset.created_at)}
            </p>

            <div className="flex items-center justify-end gap-2">
              <DatasetStatusBadge status={dataset.status} />
              <ChevronRight
                className="hidden size-3.5 text-subtle-foreground transition-transform group-hover:translate-x-0.5 md:block"
                aria-hidden
              />
            </div>

            <p className="col-span-2 text-[11px] text-muted-foreground md:hidden">
              {fileType(dataset.original_filename)} · {formatCompact(dataset.row_count)} rows ·{" "}
              {formatRelativeDate(dataset.created_at)}
            </p>
          </Link>
        </li>
      ))}
    </ul>
  );
}
