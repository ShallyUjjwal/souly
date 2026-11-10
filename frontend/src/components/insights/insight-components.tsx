"use client";

import * as React from "react";
import { Info, Lightbulb, AlertTriangle, ShieldAlert, TrendingUp, ArrowRightLeft, ListOrdered, BarChart3, FileText, Database } from "lucide-react";
import type { BusinessInsightResponse, Insight } from "@/lib/types";
import { cn } from "@/lib/utils";

/*
 * Insight rendering. Semantic discipline:
 *  - fact/change/trend/comparison/ranking/distribution/data_quality render as
 *    verified statements (they were validated against executed results).
 *  - observation renders as an observed pattern, still factual in origin.
 *  - possible_driver ALWAYS renders with its limitation and never uses
 *    causal language. The card style is visually distinct from facts.
 */

const TYPE_META: Record<
  Insight["type"],
  { icon: React.ComponentType<{ className?: string }>; label: string }
> = {
  fact: { icon: FileText, label: "Fact" },
  change: { icon: TrendingUp, label: "Change" },
  trend: { icon: TrendingUp, label: "Trend" },
  comparison: { icon: ArrowRightLeft, label: "Comparison" },
  ranking: { icon: ListOrdered, label: "Ranking" },
  distribution: { icon: BarChart3, label: "Distribution" },
  observation: { icon: Info, label: "Observation" },
  data_quality: { icon: Database, label: "Data quality" },
  possible_driver: { icon: Lightbulb, label: "Possible driver" },
};

function confidenceLabel(confidence: number): string {
  // Confidence is support-confidence (how far the evidence supports this
  // reading), NOT a probability of correctness — deliberately never shown
  // as a percentage.
  if (confidence >= 0.85) return "High confidence";
  if (confidence >= 0.6) return "Moderate confidence";
  return "Low confidence";
}

export function InsightCard({ insight }: { insight: Insight }) {
  const meta = TYPE_META[insight.type];
  const Icon = meta.icon;

  if (insight.type === "possible_driver") {
    return (
      <PossibleDriverCard insight={insight} />
    );
  }

  return (
    <div className="flex items-start gap-3 rounded-lg border border-border bg-surface px-4 py-3">
      <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0">
        <p className="text-sm leading-relaxed">{insight.statement}</p>
        <p className="mt-1 text-xs text-subtle-foreground">
          {meta.label} · {confidenceLabel(insight.confidence)}
        </p>
      </div>
    </div>
  );
}

export function PossibleDriverCard({ insight }: { insight: Insight }) {
  return (
    <div className="flex items-start gap-3 rounded-lg border border-warning/30 bg-warning-muted/50 px-4 py-3">
      <Lightbulb className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <div className="min-w-0">
        <p className="text-sm leading-relaxed">{insight.statement}</p>
        <div className="mt-2 flex items-start gap-1.5 rounded-md bg-surface/70 px-2.5 py-1.5">
          <ShieldAlert className="mt-0.5 size-3.5 shrink-0 text-warning" aria-hidden />
          <p className="text-xs leading-relaxed text-warning">
            {insight.limitations[0] ??
              "This is an observed association, not a proven cause."}
          </p>
        </div>
        <p className="mt-1 text-xs text-subtle-foreground">
          Possible driver · {confidenceLabel(insight.confidence)}
        </p>
      </div>
    </div>
  );
}

export function LimitationCard({ message }: { message: string }) {
  return (
    <div className="flex items-start gap-3 rounded-lg border border-border bg-surface-muted/50 px-4 py-3">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <p className="text-sm leading-relaxed text-muted-foreground">{message}</p>
    </div>
  );
}

/** Epistemic display order: facts first, observations next, drivers last. */
const DISPLAY_ORDER: Insight["type"][] = [
  "fact",
  "change",
  "trend",
  "comparison",
  "ranking",
  "distribution",
  "data_quality",
  "observation",
  "possible_driver",
];

/** Merge the backend's split insight collections into one display list. */
export function flattenInsights(
  insights: BusinessInsightResponse | null | undefined,
): Insight[] {
  if (!insights) return [];
  return [...insights.key_insights, ...insights.possible_drivers];
}

export function InsightList({
  insights,
  title = "Key insights",
}: {
  insights: Insight[];
  title?: string;
}) {
  if (insights.length === 0) return null;

  const sorted = [...insights].sort(
    (a, b) => DISPLAY_ORDER.indexOf(a.type) - DISPLAY_ORDER.indexOf(b.type),
  );

  return (
    <section aria-label={title} className={cn("space-y-2")}>
      <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
      <div className="space-y-2">
        {sorted.map((insight, i) => (
          <InsightCard key={`${insight.type}-${i}`} insight={insight} />
        ))}
      </div>
    </section>
  );
}
