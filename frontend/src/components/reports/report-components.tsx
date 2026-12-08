"use client";

import * as React from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import { useAutosave } from "@/lib/use-autosave";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Modal } from "@/components/ui/overlays";
import { formatInteger } from "@/lib/format";
import { cn } from "@/lib/utils";
import { VisualizationRenderer, derivedVisualizationType } from "@/components/charts/renderer";
import { ChartContainer } from "@/components/charts/chart-container";
import { InsightList, flattenInsights } from "@/components/insights/insight-components";
import { DataTable } from "@/components/ui/data-table";
import type {
  AvailableAnalysis,
  ReportBlockRendered,
  ReportBlockType,
  ReportSummary,
  AnalysisResultData,
  VisualizationType,
} from "@/lib/types";

export type ReportContent = Record<string, unknown>;

// ------------------------------------------------------------- types
export type ReportBlockViewProps = {
  block: ReportBlockRendered;
  editMode: boolean;
};

// ------------------------------------------------------------- constants
export const ANALYSIS_BACKED: ReadonlyArray<ReportBlockType> = [
  "kpi" as ReportBlockType,
  "chart",
  "table",
  "insight",
  "possible_driver",
  "analysis",
] as const;

// ------------------------------------------------------------- KpiBody
export function KpiBody({ block, value, label }: {
  block: ReportBlockRendered;
  value?: string | number;
  label?: string;
}) {
  const display = value ?? "—";
  const kpiLabel =
    (block.content?.kpi_label as string | undefined) ?? label ?? "Value";
  return (
    <div className="flex h-full flex-col justify-center">
      <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
        {kpiLabel}
      </span>
      <span className="mt-1 truncate text-3xl font-semibold tracking-tight tabular-nums">
        {display}
      </span>
      {block.title ? (
        <p className="mt-1 truncate text-xs text-muted-foreground">{block.title}</p>
      ) : null}
    </div>
  );
}

// ------------------------------------------------------------- UnavailableBody
export function UnavailableBody() {
  return (
    <div className="flex h-full flex-col items-start justify-center gap-2 rounded-lg border border-dashed border-border bg-surface-muted/40 p-4">
      <p className="flex items-center gap-1.5 text-sm font-medium">
        <svg className="size-4 text-warning" viewBox="0 0 20 20" fill="currentColor">
          <path fillRule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clipRule="evenodd" />
        </svg>
        Analysis unavailable
      </p>
      <p className="text-xs leading-relaxed text-muted-foreground">
        The analysis this block referenced no longer exists. Nothing was
        fabricated in its place — remove the block or replace it from the
        analysis picker.
      </p>
    </div>
  );
}

// ------------------------------------------------------------- ReportExecutiveSummaryBlock
export function ReportExecutiveSummaryBlock({
  block,
  editMode,
  onRemove,
}: {
  block: ReportBlockRendered;
  editMode: boolean;
  onRemove?: (block: ReportBlockRendered) => void;
}) {
  const body = (block.content as { body?: string } | null)?.body ?? "";
  return (
    <div className={cn("group relative", block.width === 2 && "md:col-span-2")}>
      <div className="rounded-xl border border-primary/20 bg-primary/5 p-4">
        <div className="flex items-center gap-2 mb-2">
          <span className="inline-flex items-center rounded-full bg-primary/10 px-2.5 py-0.5 text-[11px] font-semibold text-primary">
            Executive Summary
          </span>
          <span className="text-[11px] text-subtle-foreground">
            Document framing (verified sources)
          </span>
        </div>
        <p className="text-sm leading-relaxed text-foreground">{body}</p>
      </div>
      {editMode ? (
        <button
          type="button"
          aria-label="Remove executive summary"
          onClick={() => onRemove?.(block)}
          className="absolute -right-1 -top-1 rounded p-1 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-destructive focus-visible:opacity-100 group-hover:opacity-100"
        >
          <svg className="size-3.5" viewBox="0 0 20 20" fill="currentColor">
            <path fillRule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 011.414-1.414L10 8.586 14.293 4.293a1 1 0 011.414 1.414L11.414 10l4.293 4.293z" clipRule="evenodd" />
          </svg>
        </button>
      ) : null}
    </div>
  );
}

// ------------------------------------------------------------- ReportConclusionBlock
export function ReportConclusionBlock({
  block,
  editMode,
  onRemove,
}: {
  block: ReportBlockRendered;
  editMode: boolean;
  onRemove?: (block: ReportBlockRendered) => void;
}) {
  const body = (block.content as { body?: string } | null)?.body ?? "";
  return (
    <div className={cn("group relative", block.width === 2 && "md:col-span-2")}>
      <div className="rounded-xl border border-border bg-surface-muted/40 p-4">
        <div className="flex items-center gap-2 mb-2">
          <span className="inline-flex items-center rounded-full bg-border px-2.5 py-0.5 text-[11px] font-semibold text-muted-foreground">
            Conclusion
          </span>
          <span className="text-[11px] text-subtle-foreground">
            Document framing (verified sources)
          </span>
        </div>
        <p className="text-sm leading-relaxed text-foreground">{body}</p>
      </div>
      {editMode ? (
        <button
          type="button"
          aria-label="Remove conclusion"
          onClick={() => onRemove?.(block)}
          className="absolute -right-1 -top-1 rounded p-1 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-destructive focus-visible:opacity-100 group-hover:opacity-100"
        >
          <svg className="size-3.5" viewBox="0 0 20 20" fill="currentColor">
            <path fillRule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 011.414-1.414L10 8.586 14.293 4.293a1 1 0 011.414 1.414L11.414 10l4.293 4.293z" clipRule="evenodd" />
          </svg>
        </button>
      ) : null}
    </div>
  );
}

// ------------------------------------------------------------- ReportKPIBlock
const KPI_NUMERIC_TYPES = new Set([
  "numeric",
  "integer",
  "float",
  "decimal",
  "int",
  "double",
  "number",
]);

/**
 * Numeric columns a KPI can show: only for a single-row result (one verified
 * value per column). Grouped results have no single KPI value.
 */
export function kpiMetricColumns(result: unknown): string[] {
  if (!result || typeof result !== "object") return [];
  const columns = (result as { columns?: unknown }).columns;
  const rows = (result as { rows?: unknown }).rows;
  if (!Array.isArray(columns) || !Array.isArray(rows) || rows.length !== 1) return [];
  return columns
    .filter(
      (column): column is { name: string; type: string } =>
        !!column &&
        typeof column === "object" &&
        typeof (column as { name?: unknown }).name === "string" &&
        KPI_NUMERIC_TYPES.has((column as { type?: string }).type ?? ""),
    )
    .map((column) => column.name);
}

/**
 * The KPI value: the metric the author chose, or the only numeric measure.
 * With several measures and no choice there is no unambiguous value, so none
 * is guessed.
 */
export function resultKpi(
  result: unknown,
  metric?: string | null,
): { value: string | number; label: string } | undefined {
  const metrics = kpiMetricColumns(result);
  const name = metric && metrics.includes(metric) ? metric : metrics.length === 1 ? metrics[0] : null;
  if (!name) return undefined;
  const row = (result as { rows: unknown[] }).rows[0];
  if (!row || typeof row !== "object") return undefined;
  const value = (row as Record<string, unknown>)[name];
  if (typeof value !== "string" && typeof value !== "number") return undefined;
  return { value, label: name };
}

function chosenMetric(block: { configuration: Record<string, unknown> | null }): string | null {
  const metric = block.configuration?.metric;
  return typeof metric === "string" ? metric : null;
}

export function ReportKPIBlock({
  block,
  editMode = false,
  onConfigure,
}: {
  block: ReportBlockRendered;
  editMode?: boolean;
  onConfigure?: (block: ReportBlockRendered, configuration: Record<string, unknown>) => void;
}) {
  const metric = chosenMetric(block);
  const metrics = kpiMetricColumns(block.analysis?.result);
  const kpi = resultKpi(block.analysis?.result, metric);
  const selector =
    editMode && onConfigure && metrics.length >= 2 ? (
      <label className="mb-2 flex items-center gap-2 text-xs text-muted-foreground">
        <span>Show</span>
        <select
          aria-label="KPI metric"
          value={metric && metrics.includes(metric) ? metric : ""}
          onChange={(event) => onConfigure(block, { metric: event.target.value })}
          className="min-w-0 flex-1 rounded-md border border-border bg-surface px-2 py-1 text-xs text-foreground"
        >
          <option value="" disabled>
            Choose a verified value…
          </option>
          {metrics.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      </label>
    ) : null;
  if (!kpi) {
    return (
      <div className="flex h-full flex-col justify-center">
        {selector}
        <div className="flex flex-col items-start justify-center gap-2 rounded-xl border border-border bg-surface-muted/40 p-4">
          <p className="text-sm text-muted-foreground">
            {selector
              ? "This analysis has several verified values. Choose which one this KPI shows."
              : "This KPI cannot be represented as one unambiguous verified value."}
          </p>
        </div>
      </div>
    );
  }
  return (
    <div className="flex h-full flex-col justify-center">
      {selector}
      <KpiBody block={block} value={kpi.value} label={kpi.label} />
    </div>
  );
}

// ------------------------------------------------------------- ReportTableBlock
/**
 * A table block renders the referenced analysis's actual columns and rows.
 * Analysis-backed blocks cannot carry their own content (the backend rejects
 * it), and the report response embeds the analysis, so there is no per-block
 * fetch: "loading" means the referenced analysis is still executing. A
 * completed analysis with no result is reported as such — never as an empty
 * table, which would read as a real zero-row finding.
 */
export function ReportTableBlock({ block }: { block: ReportBlockRendered }) {
  const analysis = block.analysis;
  if (!block.analysis_available || !analysis) return <UnavailableBody />;
  if (analysis.status !== "completed") {
    return <DataTable loading />;
  }
  if (!analysis.result) {
    return (
      <div
        role="alert"
        className="rounded-lg border border-dashed border-border bg-surface-muted/40 p-4"
      >
        <p className="text-sm font-medium">This table could not be rendered</p>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
          The analysis completed without a tabular result. Nothing was
          substituted for it — remove the block or point it at a different
          analysis.
        </p>
      </div>
    );
  }
  return (
    <DataTable
      columns={analysis.result.columns}
      rows={analysis.result.rows}
      truncated={analysis.result.truncated}
      caption={`${formatInteger(analysis.result.row_count)} rows`}
      emptyMessage="This analysis returned no rows."
    />
  );
}

// ------------------------------------------------------------- AnalysisBackedBody
export function AnalysisBackedBody({
  block,
}: {
  block: ReportBlockRendered;
}) {
  const brief = block.analysis;
  const rawResult = brief?.result;
  const result: AnalysisResultData = (() => {
    if (rawResult && typeof rawResult === "object" && rawResult !== null) {
      return rawResult as AnalysisResultData;
    }
    const fallback: AnalysisResultData = {
      columns: [] as never[],
      rows: [] as never[],
      row_count: 0,
      truncated: false,
    };
    return fallback;
  })();
  const vizType: VisualizationType = brief?.visualization?.primary.type ?? derivedVisualizationType(result);
  const summaryText = block.summary ?? (block.content?.summary_text as string | undefined);
  const hasSummary = typeof summaryText === "string" && summaryText.trim().length > 0;
  const sectionSummary = hasSummary ? (
    <div className="mt-3 rounded-lg border border-border bg-surface-muted/40 p-3 space-y-2">
      <div className="flex items-center gap-2">
        <h4 className="text-xs font-semibold">Summary</h4>
        {block.summary_source_analysis_id ? (
          <span className="text-[11px] text-subtle-foreground">from {block.summary_source_analysis_id.slice(0, 8)}</span>
        ) : null}
      </div>
      <p className="text-sm leading-relaxed text-foreground">{summaryText ?? "<no summary>"}</p>
      {block.evidence && block.evidence.length > 0 ? (
        <>
          <p className="text-xs font-medium text-muted-foreground">Evidence &amp; key observations</p>
          <ul className="space-y-1 text-sm text-foreground">
            {block.evidence.slice(0, 6).map((line, i) => (
              <li key={i} className="text-xs leading-relaxed">
                <span className="text-muted-foreground">•</span> {line}
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {block.key_observation ? (
        <p className="text-sm leading-relaxed text-muted-foreground">
          <span className="font-medium">Key observation:</span> {block.key_observation}
        </p>
      ) : null}
    </div>
  ) : null;

  return (
    <div className="flex h-full min-w-0 flex-col gap-3">
      <div className="flex-1 min-h-0 overflow-hidden">
        <ChartContainer title={undefined} description={undefined} source={undefined} minHeight={160}>
          <VisualizationRenderer type={vizType} result={result} />
        </ChartContainer>
      </div>
      {sectionSummary}
    </div>
  );
}

// ------------------------------------------------------------- AddToReportDialog
export function AddToReportDialog({
  datasetId,
  analysisId,
  onAdded,
  onClose,
}: {
  datasetId: string;
  analysisId: string;
  onAdded: (reportName: string) => void;
  onClose: () => void;
}) {
  const [reports, setReports] = React.useState<ReportSummary[] | null>(null);
  const [selected, setSelected] = React.useState<string>("");
  const [creating, setCreating] = React.useState(false);
  const [newName, setNewName] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    api
      .listReports()
      .then((list) => {
        if (!alive) return;
        const forDataset = list.filter((r) => r.dataset_id === datasetId);
        setReports(forDataset);
        setSelected(forDataset[0]?.id ?? "");
        if (forDataset.length === 0) setCreating(true);
      })
      .catch(() => alive && setReports([]));
    return () => { alive = false; };
  }, [datasetId]);

  async function handleAdd() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      let reportId = selected;
      let reportName = reports?.find((r) => r.id === selected)?.name ?? "";
      if (creating) {
        const created = await api.createReport({
          dataset_id: datasetId,
          name: newName.trim() || "Untitled report",
        });
        reportId = created.id;
        reportName = created.name;
      }
      await api.addAnalysisToReport(reportId, { analysis_id: analysisId });
      onAdded(reportName);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The analysis couldn't be added to the report.");
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Add to report">
      <div className="absolute inset-0 bg-foreground/20" onClick={onClose} />
      <div className="absolute left-1/2 top-1/2 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-surface p-5 shadow-xl">
        <h2 className="text-sm font-semibold tracking-tight">Add to Report</h2>
        {reports === null ? (
          <p className="mt-4 text-sm text-muted-foreground">Loading reports…</p>
        ) : creating ? (
          <div className="mt-4">
            <label htmlFor="new-report-name" className="text-xs text-muted-foreground">
              New report name
            </label>
            <input
              id="new-report-name"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="e.g. Quarterly Business Review"
              className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm outline-none focus:border-border-strong"
            />
          </div>
        ) : reports.length === 0 ? (
          <p className="mt-3 text-sm text-muted-foreground">
            No reports for this dataset yet — create one below.
          </p>
        ) : (
          <ul className="mt-3 max-h-48 space-y-1 overflow-auto">
            {reports.map((r) => (
              <li key={r.id}>
                <button
                  type="button"
                  onClick={() => setSelected(r.id)}
                  className={cn(
                    "w-full rounded-lg border px-3 py-2 text-left text-sm transition-colors",
                    selected === r.id
                      ? "border-border-strong bg-surface-muted"
                      : "border-border hover:bg-surface-muted/60",
                  )}
                >
                  {r.name}
                  <span className="ml-2 text-xs text-muted-foreground">{r.block_count} blocks</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {!creating ? (
          <button
            type="button"
            onClick={() => setCreating(true)}
            className="mt-3 flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
          >
            <svg className="size-3.5" viewBox="0 0 20 20" fill="currentColor">
              <path fillRule="evenodd" d="M10 3a1 1 0 011 1v5h5a1 1 0 110 2h-5v5a1 1 0 11-2 0v-5H4a1 1 0 110-2h5V4a1 1 0 011-1z" clipRule="evenodd" />
            </svg>
            Create New Report
          </button>
        ) : (
          reports && reports.length > 0 ? (
            <button
              type="button"
              onClick={() => setCreating(false)}
              className="mt-3 text-sm text-muted-foreground hover:text-foreground"
            >
              Use an existing report
            </button>
          ) : null
        )}
        {error ? (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            size="sm"
            onClick={() => void handleAdd()}
            disabled={busy}
          >
            {busy ? <svg className="size-3.5 animate-spin" viewBox="0 0 24 24" fill="none"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 4.183 5.667 10 12.134 4.817-6.467 10-9.09 10-12.134h-4z"/></svg> : null}
            Add
          </Button>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------- AnalysisPickerDialog
export function AnalysisPickerDialog({
  reportId,
  onAdd,
  onClose,
}: {
  reportId: string;
  onAdd: (analysis: AvailableAnalysis) => void;
  onClose: () => void;
}) {
  const [analyses, setAnalyses] = React.useState<AvailableAnalysis[] | null>(null);
  const [busyId, setBusyId] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    api
      .listReportAnalyses(reportId)
      .then((list) => alive && setAnalyses(list))
      .catch(() => alive && setAnalyses([]));
    return () => { alive = false; };
  }, [reportId]);

  async function handleAdd(analysis: AvailableAnalysis) {
    if (busyId) return;
    setBusyId(analysis.analysis_id);
    setError(null);
    try {
      onAdd(analysis);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The analysis couldn't be added.");
      setBusyId(null);
    }
  }

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Add analysis">
      <div className="absolute inset-0 bg-foreground/20" onClick={onClose} />
      <div className="absolute left-1/2 top-1/2 w-full max-w-lg -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-surface p-5 shadow-xl">
        <h2 className="text-sm font-semibold tracking-tight">Add an analysis</h2>
        <p className="mt-1 text-xs text-muted-foreground">
          Existing verified analyses for this report&apos;s source — nothing is
          re-executed.
        </p>
        {analyses === null ? (
          <p className="mt-4 text-sm text-muted-foreground">Loading analyses…</p>
        ) : analyses.length === 0 ? (
          <p className="mt-4 text-sm text-muted-foreground">
            No completed analyses for this source yet. Run analyses from the
            Analyst workspace first.
          </p>
        ) : (
          <ul className="mt-3 max-h-72 space-y-1 overflow-auto">
            {analyses.map((a) => (
              <li key={a.analysis_id}>
                <div className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-2">
                  <div className="min-w-0">
                    <p className="truncate text-sm">{a.question}</p>
                    <p className="text-[11px] text-subtle-foreground">
                      {a.analysis_type ?? "analysis"}
                      {a.executed ? " · executed" : ""}
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void handleAdd(a)}
                    disabled={busyId !== null}
                  >
                    {busyId === a.analysis_id ? (
                      <svg className="size-3.5 animate-spin" viewBox="0 0 24 24" fill="none"><circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4"/><path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 4.183 5.667 10 12.134 4.817-6.467 10-9.09 10-12.134h-4z"/></svg>
                    ) : (
                      <svg className="size-3.5" viewBox="0 0 20 20" fill="currentColor"><path fillRule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM9.555 7.168A1 1 0 008 8v4.472l2.08 1.866a1 1 0 001.414-1.414L10 11.5V8.472a1 1 0 00-1.414-1.414L8 8.472V7.168z" clipRule="evenodd" /></svg>
                    )}
                    Add
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {error ? (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <div className="mt-5 flex justify-end">
          <Button variant="ghost" size="sm" onClick={onClose}>
            Done
          </Button>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------------------- BlockPalette
const PALETTE_ITEMS: { type: ReportBlockType; label: string; hint: string }[] = [
  { type: "title", label: "Title", hint: "Section heading" },
  { type: "text", label: "Text", hint: "Narrative paragraph" },
  { type: "kpi", label: "KPI", hint: "From an analysis" },
  { type: "chart", label: "Chart", hint: "From an analysis" },
  { type: "table", label: "Table", hint: "From an analysis" },
  { type: "insight", label: "Insight", hint: "From an analysis" },
  { type: "possible_driver", label: "Possible driver", hint: "Not a confirmed cause" },
  { type: "analysis", label: "Analysis", hint: "Full analysis card" },
  { type: "divider", label: "Divider", hint: "Visual separation" },
];

export function BlockPalette({
  onPick,
}: {
  onPick: (type: ReportBlockType) => void;
}) {
  return (
    <div className="rounded-xl border border-border bg-surface p-3" aria-label="Block palette">
      <h3 className="px-1 pb-2 text-xs font-medium uppercase tracking-wider text-subtle-foreground">
        Add block
      </h3>
      <ul className="space-y-0.5">
        {PALETTE_ITEMS.map((item) => (
          <li key={item.type}>
            <button
              type="button"
              onClick={() => onPick(item.type)}
              className="w-full rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-surface-muted"
            >
              <span className="block text-sm font-medium">{item.label}</span>
              <span className="block text-[11px] text-subtle-foreground">{item.hint}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ------------------------------------------------------------- ReportEmptyState
export function ReportEmptyState() {
  return (
    <div className="rounded-xl border border-dashed border-border bg-surface-muted/40 px-6 py-14 text-center">
      <svg className="mx-auto size-8 text-subtle-foreground" viewBox="0 0 20 20" fill="currentColor">
        <path fillRule="evenodd" d="M4 2a1 1 0 011 1v12a1 1 0 01-1 1H4a1 1 0 01-1-1V2zm6 0a1 1 0 011 1v16a1 1 0 01-1 1h-5a1 1 0 01-1-1V6a1 1 0 01-1-1h2a1 1 0 01-1-1H9a1 1 0 01-1-1H4zm4 0a1 1 0 011 1v12a1 1 0 01-1 1h5a1 1 0 01-1-1V7a1 1 0 01-1-1h-2a1 1 0 01-1-1H10z" clipRule="evenodd" />
      </svg>
      <h2 className="mt-3 text-sm font-semibold">This report is empty</h2>
      <p className="mx-auto mt-1 max-w-sm text-sm text-muted-foreground">
        Add sections, blocks, and verified analyses from the analysis picker to
        build your report.
      </p>
    </div>
  );
}

// ------------------------------------------------------------- ReportCard
export function ReportCard({ report }: { report: ReportSummary }) {
  return (
    <Card className="group transition-shadow hover:shadow-md">
      <Link href={`/reports/${report.id}`}>
        <div className="flex items-start justify-between gap-3 p-5 focus-visible:outline-2 focus-visible:outline-ring rounded-xl">
          <div className="min-w-0">
            <h3 className="truncate text-sm font-semibold tracking-tight group-hover:underline">
              {report.name}
            </h3>
            <p className="mt-0.5 text-xs text-subtle-foreground">{report.description}</p>
          </div>
          <span className="shrink-0 whitespace-nowrap text-xs text-subtle-foreground">
            {report.status}
          </span>
        </div>
        <div className="mt-3 flex items-center justify-between pt-3 text-xs text-subtle-foreground">
          <span className="truncate">{report.source_label}</span>
          <span className="shrink-0 tabular-nums">
            {report.section_count} sections · {report.block_count} blocks
          </span>
        </div>
      </Link>
    </Card>
  );
}

// ------------------------------------------------------------- ConfirmDialog
/** A destructive action the user must confirm (nothing happens on Cancel). */
export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel,
  busy = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  message: React.ReactNode;
  confirmLabel: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Modal
      open={open}
      onClose={onCancel}
      title={title}
      size="sm"
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button variant="destructive" size="sm" onClick={onConfirm} disabled={busy}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <p className="text-sm leading-relaxed text-muted-foreground">{message}</p>
    </Modal>
  );
}

// ------------------------------------------------------------- EditableTextBlock
export type SaveBlockContent = (
  block: ReportBlockRendered,
  content: Record<string, unknown>,
  expectedUpdatedAt: string | null,
) => Promise<ReportBlockRendered>;

const VARIANT_LABELS: Record<string, string> = {
  executive_summary: "Executive summary",
  conclusion: "Conclusion",
};

function storedText(block: ReportBlockRendered): string {
  const content = (block.content ?? {}) as { body?: unknown; text?: unknown; title?: unknown };
  const value = block.block_type === "title" ? (content.text ?? content.title) : content.body;
  return typeof value === "string" ? value : "";
}

/**
 * Inline editor for a text or title block. Edits autosave (debounced,
 * flushed on blur and when the editor closes); the block's updated_at travels
 * with each save so an edit made elsewhere is reported as a conflict instead
 * of being overwritten. The local draft is never discarded on failure.
 */
export function EditableTextBlock({
  block,
  onSave,
}: {
  block: ReportBlockRendered;
  onSave: SaveBlockContent;
}) {
  const isTitle = block.block_type === "title";
  const field = isTitle ? "text" : "body";
  const stored = storedText(block);
  const [draft, setDraft] = React.useState(stored);
  const [invalid, setInvalid] = React.useState<string | null>(null);
  const expected = React.useRef<string | null>(block.updated_at || null);

  const autosave = useAutosave<string>(async (value) => {
    const saved = await onSave(block, { [field]: value }, expected.current);
    expected.current = saved.updated_at || null;
  });

  // A change made elsewhere (AI apply, structure apply) while nothing local
  // is unsaved: show it. With unsaved local text the draft is kept, and the
  // next save reports the conflict.
  React.useEffect(() => {
    if ((block.updated_at || null) === expected.current || autosave.hasUnsaved) return;
    expected.current = block.updated_at || null;
    setDraft(stored);
    setInvalid(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [block.updated_at, stored]);

  function change(value: string) {
    setDraft(value);
    if (!value.trim()) {
      setInvalid(
        isTitle
          ? "A title can't be empty. The last saved title is kept."
          : "Text can't be empty. The last saved text is kept.",
      );
      autosave.cancel();
      return;
    }
    setInvalid(null);
    autosave.schedule(value);
  }

  const failure = autosave.status === "error" ? autosave.error : null;
  const conflict = failure instanceof ApiError && failure.status === 409;
  const failureText = failure
    ? failure instanceof ApiError
      ? failure.friendlyMessage
      : "The change couldn't be saved."
    : null;
  const variant = (block.content as { variant?: string } | null)?.variant;
  const label = isTitle ? "Edit title" : "Edit text";

  return (
    <div className="space-y-1.5">
      {variant && VARIANT_LABELS[variant] ? (
        <span className="inline-flex items-center rounded-full bg-primary/10 px-2.5 py-0.5 text-[11px] font-semibold text-primary">
          {VARIANT_LABELS[variant]}
        </span>
      ) : null}
      {isTitle ? (
        <input
          aria-label={label}
          value={draft}
          maxLength={500}
          onChange={(event) => change(event.target.value)}
          onBlur={() => void autosave.flush().catch(() => undefined)}
          className="w-full rounded-lg border border-border bg-surface px-2 py-1.5 text-lg font-semibold outline-none focus:border-border-strong"
        />
      ) : (
        <textarea
          aria-label={label}
          value={draft}
          maxLength={20000}
          rows={Math.min(14, Math.max(3, draft.split("\n").length + Math.ceil(draft.length / 90)))}
          onChange={(event) => change(event.target.value)}
          onBlur={() => void autosave.flush().catch(() => undefined)}
          className="w-full resize-y rounded-lg border border-border bg-surface px-3 py-2 text-sm leading-relaxed outline-none focus:border-border-strong"
        />
      )}
      {invalid ? (
        <p role="alert" className="text-xs text-destructive">
          {invalid}
        </p>
      ) : failureText ? (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-xs text-destructive">
          <span>{failureText}</span>
          {conflict ? (
            <button
              type="button"
              className="font-medium underline underline-offset-2"
              onClick={() => {
                // Explicit choice: overwrite the other change with this draft.
                expected.current = null;
                void autosave.retry().catch(() => undefined);
              }}
            >
              Save mine anyway
            </button>
          ) : (
            <button
              type="button"
              className="font-medium underline underline-offset-2"
              onClick={() => void autosave.retry().catch(() => undefined)}
            >
              Retry save
            </button>
          )}
        </div>
      ) : (
        <p aria-live="polite" className="h-4 text-[11px] text-subtle-foreground">
          {autosave.status === "pending" || autosave.status === "saving"
            ? "Saving…"
            : autosave.status === "saved"
              ? "Saved"
              : ""}
        </p>
      )}
    </div>
  );
}

// ------------------------------------------------------------- ReportBlockView
export function ReportBlockView({
  block,
  editMode,
  onRemove,
  onSaveContent,
  onConfigure,
}: {
  block: ReportBlockRendered;
  editMode: boolean;
  /** When given, the block shows its own remove button in edit mode. */
  onRemove?: (block: ReportBlockRendered) => void;
  /** When given, text and title blocks are edited inline in edit mode. */
  onSaveContent?: SaveBlockContent;
  /** When given, KPI blocks offer a metric choice in edit mode. */
  onConfigure?: (block: ReportBlockRendered, configuration: Record<string, unknown>) => void;
}) {
  // Executive summaries and conclusions are `text` blocks distinguished by
  // content.variant, so KPI is the only analysis-backed special case here.
  if (block.block_type === "kpi") {
    return block.analysis_available && block.analysis ? (
      <ReportKPIBlock block={block} editMode={editMode} onConfigure={onConfigure} />
    ) : (
      <UnavailableBody />
    );
  }

  if (editMode && onSaveContent && (block.block_type === "text" || block.block_type === "title")) {
    return <EditableTextBlock key={block.id} block={block} onSave={onSaveContent} />;
  }

  // A severed reference must not render the empty-result fallback: an empty
  // chart or table reads as "zero rows", which is a fabricated finding.
  if (
    ANALYSIS_BACKED.includes(block.block_type) &&
    (!block.analysis_available || !block.analysis)
  ) {
    return <UnavailableBody />;
  }

  if (block.block_type === "divider") {
    return (
      <div className={cn("group relative", block.width === 2 && "md:col-span-2")}>
        <hr className="w-full border-border" />
        {editMode && onRemove ? (
          <button
            type="button"
            aria-label="Remove divider"
            onClick={() => onRemove?.(block)}
            className="absolute right-0 rounded p-1 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-destructive focus-visible:opacity-100 group-hover:opacity-100"
          >
            <svg className="size-3.5" viewBox="0 0 20 20" fill="currentColor">
              <path fillRule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 011.414-1.414L10 8.586 14.293 4.293a1 1 0 011.414 1.414L11.414 10l4.293 4.293z" clipRule="evenodd" />
            </svg>
          </button>
        ) : null}
      </div>
    );
  }

  if (block.block_type === "title") {
    // The backend validates title blocks as {"text": "..."}; `title` is kept as
    // a fallback for documents created before that contract was settled.
    const content = block.content as { text?: string; title?: string; description?: string } | null;
    const title = content?.text ?? content?.title ?? "Untitled section";
    const description = content?.description;
    return (
      <div className={cn("group relative", block.width === 2 && "md:col-span-2")}>
        <h2 className={cn("text-lg font-semibold", block.width === 2 && "md:col-span-2")}>
          {title}
        </h2>
        {description ? (
          <p className="mt-1 text-sm text-muted-foreground">{description}</p>
        ) : null}
        {editMode && onRemove ? (
          <button
            type="button"
            aria-label="Remove title block"
            onClick={() => onRemove?.(block)}
            className="absolute -right-1 -top-1 rounded p-1 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-destructive focus-visible:opacity-100 group-hover:opacity-100"
          >
            <svg className="size-3.5" viewBox="0 0 20 20" fill="currentColor">
              <path fillRule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 011.414-1.414L10 8.586 14.293 4.293a1 1 0 011.414 1.414L11.414 10l4.293 4.293z" clipRule="evenodd" />
            </svg>
          </button>
        ) : null}
      </div>
    );
  }

  if (block.block_type === "text") {
    const content = block.content as { body?: string; variant?: string; summary_text?: string } | null;
    const body = content?.body ?? "";
    return (
      <div className={cn("group relative", block.width === 2 && "md:col-span-2")}>
        {content?.variant === "executive_summary" ? (
          <p className="rounded-xl border border-border bg-surface-muted/40 p-4 text-sm leading-relaxed">{body}</p>
        ) : content?.variant === "conclusion" ? (
          <p className="rounded-xl border border-border bg-surface-muted/40 p-4 text-sm leading-relaxed">{body}</p>
        ) : (
          <p className="text-sm leading-relaxed text-foreground">{body}</p>
        )}
        {editMode && onRemove ? (
          <button
            type="button"
            aria-label="Remove text block"
            onClick={() => onRemove?.(block)}
            className="absolute -right-1 -top-1 rounded p-1 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-destructive focus-visible:opacity-100 group-hover:opacity-100"
          >
            <svg className="size-3.5" viewBox="0 0 20 20" fill="currentColor">
              <path fillRule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 011.414-1.414L10 8.586 14.293 4.293a1 1 0 011.414 1.414L11.414 10l4.293 4.293z" clipRule="evenodd" />
            </svg>
          </button>
        ) : null}
      </div>
    );
  }

  if (block.block_type === "chart") {
    return <AnalysisBackedBody block={block} />;
  }

  if (block.block_type === "table") {
    return <ReportTableBlock block={block} />;
  }

  if (block.block_type === "insight") {
    const insights = flattenInsights(block.analysis?.insights);
    return <InsightList insights={insights} title={undefined} />;
  }

  if (block.block_type === "possible_driver") {
    const drivers = flattenInsights(block.analysis?.insights).filter((i) => i.type === "possible_driver");
    return drivers.length === 0 ? (
      <p className="text-sm text-muted-foreground">No possible drivers were generated for this analysis.</p>
    ) : (
      <div className="space-y-2">
        {drivers.slice(0, 3).map((d, i) => (
          <div key={i} className="rounded-lg border border-dashed border-border bg-surface-muted/40 p-3">
            <p className="text-sm leading-relaxed">{d.statement}</p>
            <p className="mt-1 flex items-center gap-1 text-[11px] text-subtle-foreground">
              <svg className="size-3" viewBox="0 0 20 20" fill="currentColor">
                <path fillRule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clipRule="evenodd" />
              </svg>
              A possible association — not a confirmed cause.
            </p>
          </div>
        ))}
      </div>
    );
  }

  if (block.block_type === "analysis") {
    return <AnalysisBackedBody block={block} />;
  }

  return null;
}
