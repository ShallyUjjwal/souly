"use client";

import * as React from "react";
import type { AnalysisResponse } from "@/lib/types";
import { VisualizationRenderer } from "@/components/charts/renderer";
import { flattenInsights, InsightList } from "@/components/insights/insight-components";
import { EvidencePanel } from "@/components/evidence/evidence-panel";

/**
 * Renders a model-analysis response inline on the model page, reusing the
 * SAME chart / insight / evidence components as single-table analysis (spec
 * §31: no second analysis interface). The model is context; the result shape
 * and its verification display are identical.
 */
export function AnalysisResultView({ analysis }: { analysis: AnalysisResponse }) {
  if (analysis.status === "needs_clarification") {
    return (
      <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
        <p className="font-medium text-amber-700 dark:text-amber-400">Clarification needed</p>
        <p className="mt-1 text-muted-foreground">
          {analysis.clarification_question ?? "Souly needs more detail to answer this question."}
        </p>
      </div>
    );
  }

  if (analysis.status !== "completed" || !analysis.result) {
    return (
      <div className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
        <p className="font-medium">This analysis couldn&apos;t be completed.</p>
        {analysis.error ? <p className="mt-1 text-sm">{analysis.error.message}</p> : null}
        {analysis.status === "validation_failed" ? (
          <p className="mt-1 text-sm">
            The generated query was blocked by safety validation before it could run.
          </p>
        ) : null}
      </div>
    );
  }

  const insights = analysis.insights ? flattenInsights(analysis.insights) : [];

  return (
    <div className="space-y-4">
      {analysis.summary ? <p className="text-sm font-medium">{analysis.summary}</p> : null}
      <VisualizationRenderer
        type={analysis.visualization?.primary.type ?? "table"}
        result={analysis.result}
      />
      {insights.length > 0 ? <InsightList insights={insights} /> : null}
      <EvidencePanel
        analysis={analysis}
        datasetName={analysis.evidence?.dataset_name ?? undefined}
      />
    </div>
  );
}
