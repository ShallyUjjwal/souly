import Link from "next/link";
import { ChevronRight, MessageSquareText } from "lucide-react";

import type { CachedAnalysis, Dataset, RecentAnalysisEntry } from "@/lib/types";
import { formatRelativeDate } from "@/lib/format";
import { EmptyState } from "@/components/ui/feedback";
import { StatusBadge, type StatusTone } from "@/components/ui/status-badge";

function statusTone(status: string | undefined): StatusTone | null {
  if (!status) return null;
  if (status === "completed" || status === "validated") return "verified";
  if (status === "execution_failed" || status === "generation_failed") return "failed";
  if (status === "needs_clarification") return "warning";
  if (
    status === "pending" ||
    status === "generated" ||
    status === "executing"
  ) {
    return "processing";
  }
  return null;
}

export function RecentAnalyses({
  analyses,
  details,
  datasets,
  questionLimit = 5,
}: {
  analyses: RecentAnalysisEntry[];
  details: Record<string, CachedAnalysis>;
  datasets: Dataset[];
  questionLimit?: number;
}) {
  if (analyses.length === 0) {
    return (
      <EmptyState
        compact
        icon={<MessageSquareText aria-hidden />}
        title="No analyses yet"
        description="Ask a business question above. Verified results will appear here."
        className="m-5"
      />
    );
  }

  return (
    <ul className="divide-y divide-border">
      {analyses.slice(0, questionLimit).map((entry) => {
        const detail = details[entry.analysis_id];
        const dataset = detail?.dataset_id
          ? datasets.find((item) => item.id === detail.dataset_id)
          : undefined;
        const tone = statusTone(detail?.status);
        return (
          <li key={entry.analysis_id}>
            <Link
              href={`/analysis/${entry.analysis_id}`}
              className="group flex items-start gap-3 px-5 py-3.5 transition-colors hover:bg-surface-muted/60"
            >
              <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md border border-border bg-surface-raised text-subtle-foreground">
                <MessageSquareText className="size-3.5" aria-hidden />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium text-foreground group-hover:text-accent">
                  {entry.question}
                </span>
                <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-muted-foreground">
                  {dataset ? <span className="truncate">{dataset.name}</span> : null}
                  {dataset ? <span aria-hidden>·</span> : null}
                  <span>{formatRelativeDate(entry.created_at)}</span>
                </span>
              </span>
              <span className="flex shrink-0 items-center gap-1.5">
                {tone ? <StatusBadge status={tone} /> : null}
                <ChevronRight
                  className="size-3.5 text-subtle-foreground transition-transform group-hover:translate-x-0.5"
                  aria-hidden
                />
              </span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
