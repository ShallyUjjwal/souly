"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Sparkles } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { Dataset } from "@/lib/types";
import { QuestionInput } from "@/components/analyst/question-input";
import { SuggestedQuestions } from "@/components/analyst/suggested-questions";
import { Alert } from "@/components/ui/feedback";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { StatusBadge } from "@/components/ui/status-badge";

const SUGGESTED = [
  "Show revenue by region",
  "Show the monthly trend of my main metric",
  "Which segments contribute the most?",
];

export function AskSouly({ datasets }: { datasets: Dataset[] }) {
  const router = useRouter();
  const ready = React.useMemo(
    () => datasets.filter((dataset) => dataset.status === "ready"),
    [datasets],
  );
  const [datasetId, setDatasetId] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!ready.some((dataset) => dataset.id === datasetId)) {
      setDatasetId(ready[0]?.id ?? "");
    }
  }, [ready, datasetId]);

  const selected = ready.find((dataset) => dataset.id === datasetId);

  async function ask(question: string) {
    if (!selected) return;
    setSubmitting(true);
    setError(null);
    try {
      const analysis = await api.queryAnalysis(selected.id, question);
      router.push(`/analysis/${analysis.analysis_id}`);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.friendlyMessage
          : "The question could not be analyzed. Please try again.",
      );
      setSubmitting(false);
    }
  }

  return (
    <Card
      id="ask-souly"
      className="scroll-mt-6 overflow-hidden border-accent/20 bg-accent-muted/30"
    >
      <div className="flex flex-col gap-5 p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-accent text-accent-foreground shadow-xs">
              <Sparkles className="size-4" aria-hidden />
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-section font-semibold tracking-[-0.02em] text-foreground">
                  Ask Souly
                </h2>
                <StatusBadge status="info" label="AI proposes" />
              </div>
              <p className="mt-1 max-w-xl text-xs leading-5 text-muted-foreground">
                Start with a business question. Souly proposes a plan, the
                backend validates and executes the SQL, and you decide what to
                trust.
              </p>
            </div>
          </div>
          <Link
            href="/analyst"
            className={buttonVariants({ variant: "ghost", size: "sm" })}
          >
            Open AI Analyst <ArrowRight aria-hidden />
          </Link>
        </div>

        {ready.length > 0 ? (
          <>
            <div className="flex flex-col gap-1.5 sm:max-w-xs">
              <label
                htmlFor="dashboard-dataset"
                className="text-[11px] font-medium text-muted-foreground"
              >
                Dataset
              </label>
              <Select
                id="dashboard-dataset"
                value={datasetId}
                onChange={(event) => setDatasetId(event.target.value)}
                aria-label="Choose a dataset"
              >
                {ready.map((dataset) => (
                  <option key={dataset.id} value={dataset.id}>
                    {dataset.name}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <QuestionInput
                id="dashboard-question"
                onSubmit={(question) => void ask(question)}
                loading={submitting}
                disabled={!selected}
                placeholder={
                  selected
                    ? `Ask about “${selected.name}”…`
                    : "Select a dataset to begin"
                }
                hint={false}
              />
              <SuggestedQuestions
                className="mt-3"
                questions={SUGGESTED}
                onSelect={(question) => void ask(question)}
              />
            </div>
            {error ? <Alert tone="error">{error}</Alert> : null}
            <p className="text-[11px] leading-5 text-subtle-foreground">
              Every result is shown only after backend validation. AI output is
              clearly labelled and never presented as a verified fact.
            </p>
          </>
        ) : (
          <div className="flex flex-col items-start justify-between gap-4 rounded-panel border border-border bg-surface px-4 py-4 sm:flex-row sm:items-center">
            <div>
              <p className="text-[13px] font-medium text-foreground">
                Upload a dataset to ask your first question
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                Souly will profile it, then validate every query it runs.
              </p>
            </div>
            <Link
              href="/datasets"
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              Go to datasets
            </Link>
          </div>
        )}
      </div>
    </Card>
  );
}
