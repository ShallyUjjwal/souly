"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowUpRight, Lightbulb, SearchCheck } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { CachedAnalysis, Dataset, Insight } from "@/lib/types";
import { flattenInsights, InsightCard } from "@/components/insights/insight-components";
import { PageHeader } from "@/components/ui/page-header";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";
import { Select } from "@/components/ui/select";

interface InsightEntry {
  insight: Insight;
  analysis: CachedAnalysis;
  datasetName: string;
}

export default function InsightsPage() {
  const [entries, setEntries] = React.useState<InsightEntry[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [type, setType] = React.useState("all");
  const [retry, setRetry] = React.useState(0);

  React.useEffect(() => {
    let alive = true;
    async function load() {
      try {
        const [recent, datasets] = await Promise.all([
          api.listRecentAnalyses(8),
          api.listDatasets(),
        ]);
        const names = new Map<string, string>(datasets.map((dataset: Dataset) => [dataset.id, dataset.name]));
        const details = await Promise.allSettled(
          recent.map((entry) => api.getAnalysis(entry.analysis_id)),
        );
        const next: InsightEntry[] = [];
        for (const result of details) {
          if (result.status !== "fulfilled") continue;
          const analysis = result.value;
          for (const insight of flattenInsights(analysis.insights)) {
            next.push({
              insight,
              analysis,
              datasetName: analysis.dataset_id ? names.get(analysis.dataset_id) ?? "Dataset" : "Dataset",
            });
          }
        }
        if (alive) setEntries(next);
      } catch (caught) {
        if (alive) {
          setError(
            caught instanceof ApiError
              ? caught.friendlyMessage
              : "Insights could not be loaded.",
          );
        }
      }
    }
    void load();
    return () => {
      alive = false;
    };
  }, [retry]);

  const visible = (entries ?? []).filter(
    (entry) => type === "all" || entry.insight.type === type,
  );
  const types = Array.from(new Set((entries ?? []).map((entry) => entry.insight.type)));

  return (
    <div className="mx-auto w-full max-w-5xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Intelligence"
        title="Insights"
        description="Verified observations extracted from recent analyses. Each card links back to the SQL, rows and limitations that support it."
        actions={
          <Link href="/analyst">
            <Button variant="outline"><SearchCheck className="size-3.5" aria-hidden /> Investigate further</Button>
          </Link>
        }
      />

      {error ? (
        <ErrorState className="mt-8" description={error} onRetry={() => setRetry((value) => value + 1)} />
      ) : entries === null ? (
        <LoadingState className="mt-8" label="Loading insights" rows={4} />
      ) : entries.length === 0 ? (
        <EmptyState
          className="mt-8"
          icon={<Lightbulb aria-hidden />}
          title="No verified insights yet"
          description="Run a question through Ask Souly or the AI Analyst. Insights appear only when the backend generated them from an executed result — they are never fabricated here."
          action={<Link href="/ask"><Button>Ask Souly</Button></Link>}
        />
      ) : (
        <>
          <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
            <p className="text-xs text-muted-foreground">
              {entries.length} insight{entries.length === 1 ? "" : "s"} from your recent verified analyses
            </p>
            <Select value={type} onChange={(event) => setType(event.target.value)} aria-label="Filter insight type" wrapperClassName="w-44">
              <option value="all">All insight types</option>
              {types.map((value) => (
                <option key={value} value={value}>{value.replaceAll("_", " ")}</option>
              ))}
            </Select>
          </div>

          {visible.length === 0 ? (
            <EmptyState
              className="mt-6"
              compact
              title="No insights of this type"
              description="Choose another insight type to see the available observations."
            />
          ) : (
            <ul className="mt-5 space-y-3">
              {visible.map((entry, index) => (
                <li key={`${entry.analysis.analysis_id}-${entry.insight.type}-${index}`}>
                  <Card className="p-1.5">
                    <Link href={`/analysis/${entry.analysis.analysis_id}`} className="group block rounded-[10px] p-3 transition-colors hover:bg-surface-muted/40">
                      <InsightCard insight={entry.insight} />
                      <div className="mt-2 flex flex-wrap items-center gap-2 px-1 text-[10px] text-subtle-foreground">
                        <span className="rounded-full border border-border px-1.5 py-0.5">{entry.datasetName}</span>
                        <span className="min-w-0 truncate">{entry.analysis.question}</span>
                        <span className="ml-auto flex shrink-0 items-center gap-1">
                          View evidence
                          <ArrowUpRight className="size-3 transition-colors group-hover:text-accent" aria-hidden />
                        </span>
                      </div>
                    </Link>
                  </Card>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
