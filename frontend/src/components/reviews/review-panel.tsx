"use client";

import * as React from "react";
import { api } from "@/lib/api";
import type { CachedAnalysis, HumanEvaluation } from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EvaluationForm } from "@/components/reviews/evaluation-form";
import { EvaluationSummary } from "@/components/reviews/evaluation-summary";

interface ReviewPanelProps {
  analysisId: string;
  analysis: CachedAnalysis | null;
}

export function ReviewPanel({ analysisId, analysis }: ReviewPanelProps) {
  const [evaluations, setEvaluations] = React.useState<HumanEvaluation[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [submitted, setSubmitted] = React.useState<HumanEvaluation | null>(null);

  React.useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .listAnalysisEvaluations(analysisId)
      .then((response) => {
        if (!cancelled) setEvaluations(response.evaluations);
      })
      .catch(() => {
        if (!cancelled) setError("Could not load existing evaluations.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [analysisId]);

  if (!analysis) return null;

  if (loading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Human evaluation</CardTitle>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground">Loading…</CardContent>
      </Card>
    );
  }

  if (error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Human evaluation</CardTitle>
        </CardHeader>
        <CardContent className="text-sm text-destructive">{error}</CardContent>
      </Card>
    );
  }

  const existing = submitted ?? evaluations[0] ?? null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Human evaluation</CardTitle>
        <p className="text-xs text-muted-foreground">
          A separate, independent review of this analysis. This never changes the
          analysis result or the AI judge’s verdict.
        </p>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {/* Question and evidence context from the analysis itself. */}
        <div className="text-sm">
          <p className="text-muted-foreground">Question</p>
          <p className="mt-1 font-medium">{analysis.question}</p>
          {analysis.sql?.query ? (
            <details className="mt-2 text-xs">
              <summary className="cursor-pointer text-muted-foreground">Query</summary>
              <code className="block overflow-x-auto rounded-control bg-surface-muted px-3 py-2">
                {analysis.sql.query}
              </code>
            </details>
          ) : null}
          {analysis.result ? (
            <p className="mt-1 text-xs text-muted-foreground">
              Result: {analysis.result.row_count} row(s) from the executed query.
            </p>
          ) : null}
        </div>

        {existing ? (
          <div className="flex flex-col gap-2">
            <p className="text-xs font-medium text-muted-foreground">Your review</p>
            <EvaluationSummary evaluation={existing} />
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            <p className="text-xs font-medium text-muted-foreground">Your review</p>
            <EvaluationForm
              analysisId={analysisId}
              onSubmitted={(evaluation) => {
                setSubmitted(evaluation);
                setEvaluations((prev) => [evaluation, ...prev]);
              }}
            />
          </div>
        )}
      </CardContent>
    </Card>
  );
}
