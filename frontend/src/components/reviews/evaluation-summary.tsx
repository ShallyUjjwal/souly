"use client";

import * as React from "react";
import { Star } from "lucide-react";
import type { HumanEvaluation } from "@/lib/types";

const CORRECTNESS_LABELS: Record<HumanEvaluation["correctness"], string> = {
  correct: "Correct",
  partially_correct: "Partially correct",
  incorrect: "Incorrect",
  cannot_determine: "Cannot determine",
};

const QUALITY_LABELS: Record<number, string> = {
  1: "Poor",
  2: "Fair",
  3: "Good",
  4: "Very good",
  5: "Excellent",
};

function formatDate(value: string): string {
  try {
    return new Date(value).toLocaleString("en-US", {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return value;
  }
}

export function EvaluationSummary({ evaluation }: { evaluation: HumanEvaluation }) {
  return (
    <div className="flex flex-col gap-3">
      <div>
        <p className="text-xs font-medium text-muted-foreground">Verdict</p>
        <p className="text-sm font-medium">{CORRECTNESS_LABELS[evaluation.correctness]}</p>
      </div>
      <div>
        <p className="text-xs font-medium text-muted-foreground">Quality rating</p>
        <div className="mt-1 flex items-center gap-1" aria-label={`Quality rating ${evaluation.quality_rating} of 5`}>
          {[1, 2, 3, 4, 5].map((score) => (
            <Star
              key={score}
              className={score <= evaluation.quality_rating ? "h-4 w-4 fill-current" : "h-4 w-4 text-muted-foreground"}
              aria-hidden
            />
          ))}
          <span className="ml-1 text-xs text-muted-foreground">
            {evaluation.quality_rating}/5 — {QUALITY_LABELS[evaluation.quality_rating] ?? ""}
          </span>
        </div>
      </div>
      {evaluation.feedback ? (
        <p className="rounded-control bg-surface-muted px-3 py-2 text-sm">{evaluation.feedback}</p>
      ) : null}
      <p className="text-xs text-muted-foreground">
        Reviewed by {evaluation.reviewer.display_name ?? "this workspace member"}
      </p>
      <p className="text-[11px] text-muted-foreground">Recorded {formatDate(evaluation.created_at)}</p>
    </div>
  );
}
