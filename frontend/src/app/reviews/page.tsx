"use client";

import * as React from "react";
import Link from "next/link";
import { FileText, ListChecks } from "lucide-react";

import { api } from "@/lib/api";
import type { HumanEvaluation, PendingReview } from "@/lib/types";
import { formatDate } from "@/lib/format";
import { PageHeader } from "@/components/ui/page-header";
import { Badge } from "@/components/ui/badge";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";

const CORRECTNESS_LABELS: Record<HumanEvaluation["correctness"], string> = {
  correct: "Correct",
  partially_correct: "Partially correct",
  incorrect: "Incorrect",
  cannot_determine: "Cannot determine",
};

export default function ReviewsPage() {
  const [pending, setPending] = React.useState<PendingReview[] | null>(null);
  const [evaluations, setEvaluations] = React.useState<HumanEvaluation[] | null>(null);
  const [summary, setSummary] = React.useState<null | {
    total: number;
    reviewers: number;
    reviewed_analyses: number;
    completed_analyses: number;
    coverage: number;
    pending_for_reviewer: number;
  }>(null);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    Promise.all([api.listPendingReviews(), api.listEvaluations(), api.evaluationSummary()])
      .then(([pendingList, evaluationList, summaryResponse]) => {
        if (!alive) return;
        setPending(pendingList.analyses);
        setEvaluations(evaluationList.evaluations);
        setSummary({
          total: summaryResponse.total,
          reviewers: summaryResponse.reviewers,
          reviewed_analyses: summaryResponse.reviewed_analyses,
          completed_analyses: summaryResponse.completed_analyses,
          coverage: summaryResponse.coverage,
          pending_for_reviewer: summaryResponse.pending_for_reviewer,
        });
      })
      .catch(() => {
        if (alive) setError("We couldn't load the reviews. Please try again.");
      });
    return () => {
      alive = false;
    };
  }, []);

  if (error) return <ErrorState title="Couldn't load reviews" description={error} />;

  if (pending === null || evaluations === null || summary === null) {
    return <LoadingState label="Loading reviews…" />;
  }

  return (
    <div className="mx-auto w-full max-w-4xl px-5 py-8 sm:px-6 lg:px-10">
      <PageHeader
        eyebrow="Workspace"
        title="Reviews"
        description="Human reviews of completed analyses. Independent of the AI judge."
      />
      <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
        <Badge>{summary.total} total</Badge>
        <Badge>{summary.reviewers} reviewers</Badge>
        <Badge>{summary.reviewed_analyses}/{summary.completed_analyses} analyses reviewed</Badge>
        <Badge>{summary.pending_for_reviewer} still awaiting your review</Badge>
      </div>

      <section aria-label="Pending reviews" className="mt-6">
        <h2 className="flex items-center gap-2 text-section font-semibold tracking-[-0.01em]">
          <ListChecks className="h-4 w-4" aria-hidden />
          Awaiting review
        </h2>
        {pending.length === 0 ? (
          <EmptyState
            title="Nothing awaiting review"
            description="Every completed analysis in your workspace has a review."
          />
        ) : (
          <ul className="mt-3 flex flex-col gap-2">
            {pending.map((row) => (
              <li key={row.analysis_id} className="rounded-control border border-border bg-surface p-3">
                <Link href={`/analysis/${row.analysis_id}`} className="font-medium hover:underline">
                  {row.question}
                </Link>
                <p className="text-xs text-muted-foreground">
                  {row.dataset_name} · {formatDate(row.created_at)}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-label="Existing evaluations" className="mt-8">
        <h2 className="flex items-center gap-2 text-section font-semibold tracking-[-0.01em]">
          <FileText className="h-4 w-4" aria-hidden />
          Existing evaluations
        </h2>
        {evaluations.length === 0 ? (
          <EmptyState
            title="No evaluations yet"
            description="Submit a human review from an analysis page."
          />
        ) : (
          <ul className="mt-3 flex flex-col gap-2">
            {evaluations.map((row) => (
              <li key={row.id} className="rounded-control border border-border bg-surface p-3">
                <Link href={`/analysis/${row.analysis_id}`} className="font-medium hover:underline">
                  {row.analysis_id}
                </Link>
                <p className="mt-1 text-sm">
                  {CORRECTNESS_LABELS[row.correctness]} · {row.quality_rating}/5
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
