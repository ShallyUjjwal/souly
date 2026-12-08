"use client";

import * as React from "react";
import { CheckCircle2, XCircle, Code2, X, Clock3, Rows3, Database, GitBranch } from "lucide-react";
import { executedSql, type CachedAnalysis } from "@/lib/types";
import { formatDuration, formatInteger } from "@/lib/format";
import { Button } from "@/components/ui/button";

const ANALYSIS_TYPE_LABELS: Record<string, string> = {
  kpi: "KPI",
  aggregation: "Aggregation",
  ranking: "Ranking",
  trend: "Trend",
  comparison: "Comparison",
  distribution: "Distribution",
  segmentation: "Segmentation",
  anomaly: "Anomaly",
  correlation: "Correlation",
  driver_analysis: "Driver analysis",
  exploratory: "Exploratory",
};

export function VerificationBadge({ verified, label }: { verified: boolean; label: string }) {
  return (
    <li className="flex items-center gap-2 text-sm">
      {verified ? (
        <CheckCircle2 className="size-4 shrink-0 text-success" aria-hidden />
      ) : (
        <XCircle className="size-4 shrink-0 text-destructive" aria-hidden />
      )}
      {label}
    </li>
  );
}

export function SQLViewer({
  sql,
  open,
  onClose,
}: {
  sql: string;
  open: boolean;
  onClose: () => void;
}) {
  // Drawer with Escape-to-close and focus-visible dismissal controls.
  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Generated SQL">
      <div className="absolute inset-0 bg-foreground/20" onClick={onClose} />
      <div className="absolute inset-y-0 right-0 flex w-full max-w-xl flex-col shadow-xl animate-enter">
        <div className="flex items-center justify-between border-b border-border bg-surface px-5 py-4">
          <h2 className="text-sm font-semibold">Generated SQL</h2>
          <Button variant="ghost" size="icon" onClick={onClose} aria-label="Close SQL viewer">
            <X aria-hidden />
          </Button>
        </div>
        <div className="flex-1 overflow-auto bg-surface px-5 py-4">
          <pre className="whitespace-pre-wrap rounded-lg bg-surface-muted p-4 font-mono text-xs leading-relaxed text-foreground">
            <code>{sql}</code>
          </pre>
          <p className="mt-3 text-xs text-muted-foreground">
            Every query is re-validated (read-only, dataset-isolated) before it ever
            runs. This SQL was executed against your data.
          </p>
        </div>
      </div>
    </div>
  );
}

export function EvidencePanel({
  analysis,
  datasetName,
}: {
  /**
   * Works with AnalysisResponse and the client-cached brief (evidence/
   * metadata are optional there; the panel degrades gracefully).
   */
  analysis: Pick<
    CachedAnalysis,
    "analysis_type" | "sql" | "insights" | "evidence" | "metadata"
  >;
  datasetName?: string;
}) {
  const [sqlOpen, setSqlOpen] = React.useState(false);
  const m = analysis.metadata;

  return (
    <section aria-label="Evidence" className="rounded-xl border border-border bg-surface p-5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold tracking-tight">Evidence</h2>
        {analysis.sql ? (
          <Button variant="outline" size="sm" onClick={() => setSqlOpen(true)}>
            <Code2 aria-hidden />
            View SQL
          </Button>
        ) : null}
      </div>

      <ul className="mt-4 space-y-2">
        <VerificationBadge
          verified={analysis.evidence?.validated_sql ?? false}
          label="SQL validated"
        />
        <VerificationBadge
          verified={analysis.evidence?.executed ?? false}
          label="Query executed"
        />
        {analysis.evidence?.executed ? (
          <VerificationBadge verified label="Result returned" />
        ) : null}
      </ul>

      <dl className="mt-5 space-y-2.5 border-t border-border pt-4 text-sm">
        <div className="flex items-center justify-between gap-4">
          <dt className="flex items-center gap-2 text-muted-foreground">
            <Database className="size-3.5" aria-hidden /> Dataset
          </dt>
          <dd className="font-medium">{datasetName?.trim() || "—"}</dd>
        </div>
        <div className="flex items-center justify-between gap-4">
          <dt className="flex items-center gap-2 text-muted-foreground">
            <GitBranch className="size-3.5" aria-hidden /> Analysis type
          </dt>
          <dd className="font-medium">
            {analysis.analysis_type
              ? (ANALYSIS_TYPE_LABELS[analysis.analysis_type] ?? analysis.analysis_type)
              : "—"}
          </dd>
        </div>
        {m ? (
          <>
            <div className="flex items-center justify-between gap-4">
              <dt className="flex items-center gap-2 text-muted-foreground">
                <Rows3 className="size-3.5" aria-hidden /> Rows analyzed
              </dt>
              <dd className="font-medium tabular-nums">{formatInteger(m.row_count)}</dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="flex items-center gap-2 text-muted-foreground">
                <Clock3 className="size-3.5" aria-hidden /> Execution
              </dt>
              <dd className="font-medium tabular-nums">{formatDuration(m.execution_time_ms)}</dd>
            </div>
          </>
        ) : null}
      </dl>

      {analysis.sql ? (
        <SQLViewer
          sql={executedSql(analysis.sql) ?? analysis.sql.query}
          open={sqlOpen}
          onClose={() => setSqlOpen(false)}
        />
      ) : null}
    </section>
  );
}
