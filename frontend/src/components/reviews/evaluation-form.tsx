"use client";

import * as React from "react";
import { Star } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { HumanCorrectness, HumanEvaluation, HumanEvaluationInput } from "@/lib/types";
import { Button } from "@/components/ui/button";

const CORRECTNESS_OPTIONS: {
  value: HumanCorrectness;
  label: string;
  hint: string;
}[] = [
  { value: "correct", label: "Correct", hint: "The answer matches the verified result." },
  { value: "partially_correct", label: "Partially correct", hint: "Some parts match, some are missing or wrong." },
  { value: "incorrect", label: "Incorrect", hint: "The answer contradicts the verified result." },
  { value: "cannot_determine", label: "Cannot determine", hint: "The question cannot be answered from the evidence." },
];

const QUALITY_LABELS: Record<number, string> = {
  1: "Poor",
  2: "Fair",
  3: "Good",
  4: "Very good",
  5: "Excellent",
};

interface EvaluationFormProps {
  analysisId: string;
  onSubmitted: (evaluation: HumanEvaluation) => void;
  feedbackLimit?: number;
}

export function EvaluationForm({ analysisId, onSubmitted, feedbackLimit = 4000 }: EvaluationFormProps) {
  const [correctness, setCorrectness] = React.useState<HumanCorrectness | null>(null);
  const [qualityRating, setQualityRating] = React.useState<number>(0);
  const [feedback, setFeedback] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  // Stable per submission attempt: a retry after a failed request reuses the
  // token only for the same reviewer/attempt, which the backend treats as an
  // idempotent replay of the stored row.
  const tokenRef = React.useRef<string | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!correctness || qualityRating < 1 || submitting) return;
    setSubmitting(true);
    setError(null);
    if (tokenRef.current === null) {
      tokenRef.current = crypto.randomUUID();
    }
    try {
      const evaluation = await api.submitEvaluation(analysisId, {
        correctness,
        quality_rating: qualityRating,
        feedback: feedback.trim() ? feedback.trim() : null,
        submission_token: tokenRef.current,
      });
      onSubmitted(evaluation);
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Submission failed.";
      setError(message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <div>
        <p className="text-xs font-medium text-muted-foreground">Correctness</p>
        <div
          role="radiogroup"
          aria-label="Correctness"
          className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4"
        >
          {CORRECTNESS_OPTIONS.map((option) => {
            const selected = correctness === option.value;
            return (
              <button
                key={option.value}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => setCorrectness(option.value)}
                className={
                  "rounded-control border px-3 py-2 text-left text-sm " +
                  (selected
                    ? "border-accent bg-accent-muted text-foreground"
                    : "border-border bg-surface text-foreground hover:bg-surface-muted")
                }
              >
                <span className="font-medium">{option.label}</span>
                <span className="mt-1 block text-[11px] text-muted-foreground">
                  {option.hint}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div>
        <p className="text-xs font-medium text-muted-foreground">Quality rating</p>
        <div className="mt-2 flex gap-1" role="radiogroup" aria-label="Quality rating">
          {[1, 2, 3, 4, 5].map((score) => (
            <button
              key={score}
              type="button"
              role="radio"
              aria-checked={qualityRating === score}
              aria-label={`Rating ${score}: ${QUALITY_LABELS[score]}`}
              onClick={() => setQualityRating(score)}
              className={
                "rounded-sm border p-1 " +
                (qualityRating === score
                  ? "border-accent bg-accent text-accent-foreground"
                  : "border-border bg-surface text-muted-foreground hover:bg-surface-muted")
              }
            >
              <Star className="h-4 w-4" aria-hidden />
            </button>
          ))}
        </div>
        <p className="mt-1 text-[11px] text-muted-foreground">
          {qualityRating > 0 ? QUALITY_LABELS[qualityRating] : "Pick a rating from 1 to 5"}
        </p>
      </div>

      <div>
        <label htmlFor="evaluation-feedback" className="text-xs font-medium text-muted-foreground">
          Feedback (optional, max {feedbackLimit} characters)
        </label>
        <textarea
          id="evaluation-feedback"
          value={feedback}
          onChange={(event) => setFeedback(event.target.value)}
          maxLength={feedbackLimit}
          rows={3}
          className="mt-2 w-full rounded-control border border-border bg-surface px-3 py-2 text-sm text-foreground"
        />
      </div>

      {error ? <p className="text-sm text-error">{error}</p> : null}

      <Button type="submit" loading={submitting} disabled={submitting || !correctness || qualityRating < 1}>
        Submit evaluation
      </Button>
    </form>
  );
}
