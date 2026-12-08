"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  ChevronDown,
  Code2,
  Download,
  Filter,
  Info,
  LayoutDashboard,
  RotateCcw,
  ShieldCheck,
  X,
} from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type {
  AnalysisResultData,
  ChartRecommendation,
  DashboardFilter,
  DashboardTimeGranularity,
  DatasetOverviewResponse,
  EvidenceInsight,
  MetricKPI,
  OverviewSlicer,
} from "@/lib/types";
import { executedSql } from "@/lib/types";
import { formatCompact, formatInteger } from "@/lib/format";
import { Alert, EmptyState, ErrorState } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { SQLPanel } from "@/components/ui/sql-panel";
import { VisualizationRenderer } from "@/components/charts/renderer";
import { cn } from "@/lib/utils";

type CrossFilter = { column: string; value: string } | null;

const GRANULARITIES: DashboardTimeGranularity[] = ["year", "quarter", "month", "week", "day"];

// ------------------------------------------------------------- helpers

function fmt(value: number | null | undefined, opts: { pct?: boolean; compact?: boolean } = {}): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  if (opts.pct) return `${value.toFixed(1)}%`;
  if (opts.compact && Math.abs(value) >= 10_000) return formatCompact(value);
  if (Number.isInteger(value)) return formatInteger(value);
  return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function metricValue(kpi: MetricKPI): string {
  if (kpi.semantic_type === "percentage" && kpi.value !== null) {
    // Fractions (0..1) display as percentages; 0..100 values already are.
    return kpi.value <= 1 ? fmt(kpi.value * 100, { pct: true }) : fmt(kpi.value, { pct: true });
  }
  return fmt(kpi.value, { compact: true });
}

/** CSV with spreadsheet-formula neutralisation (same rule as the backend export). */
export function toCsv(result: AnalysisResultData): string {
  const escape = (raw: unknown) => {
    let text = raw === null || raw === undefined ? "" : String(raw);
    if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
    return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const header = result.columns.map((c) => escape(c.name)).join(",");
  const lines = result.rows.map((row) => result.columns.map((c) => escape(row[c.name])).join(","));
  return [header, ...lines].join("\n");
}

function download(filename: string, text: string) {
  const blob = new Blob([text], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function describe(filter: DashboardFilter): string {
  const v = filter.value;
  const value = Array.isArray(v) ? v.join(", ") : String(v ?? "");
  const op = { eq: "=", neq: "≠", gt: ">", gte: "≥", lt: "<", lte: "≤", in: "is", between: "between" }[
    filter.operator as string
  ];
  return `${filter.column} ${op ?? filter.operator} ${value}`;
}

// --------------------------------------------------------------- slicers

function CategorySlicer({
  slicer,
  selected,
  onChange,
}: {
  slicer: OverviewSlicer;
  selected: string[];
  onChange: (values: string[]) => void;
}) {
  const toggle = (value: string) =>
    onChange(selected.includes(value) ? selected.filter((v) => v !== value) : [...selected, value]);
  return (
    <details className="group relative">
      <summary className="flex h-8 cursor-pointer list-none items-center gap-1.5 rounded-control border border-border bg-surface px-2.5 text-xs hover:bg-surface-muted">
        <span className="font-medium">{slicer.label}</span>
        <span className="text-muted-foreground">{selected.length ? `${selected.length} selected` : "All"}</span>
        <ChevronDown className="size-3.5 text-subtle-foreground transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <fieldset className="absolute z-20 mt-1 max-h-72 w-60 overflow-auto rounded-panel border border-border bg-surface p-2 shadow-panel">
        <legend className="sr-only">{slicer.label} values</legend>
        {slicer.options.map((option) => (
          <label key={option.value} className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 text-xs hover:bg-surface-muted">
            <input type="checkbox" checked={selected.includes(option.value)} onChange={() => toggle(option.value)} />
            <span className="min-w-0 flex-1 truncate">{option.value}</span>
            <span className="tabular-nums text-subtle-foreground">{formatInteger(option.count)}</span>
          </label>
        ))}
        {slicer.options_truncated ? (
          <p className="px-1.5 pt-1 text-[11px] text-subtle-foreground">Showing the most frequent values.</p>
        ) : null}
      </fieldset>
    </details>
  );
}

function RangeSlicer({
  slicer,
  from,
  to,
  onChange,
}: {
  slicer: OverviewSlicer;
  from: string;
  to: string;
  onChange: (from: string, to: string) => void;
}) {
  const type = slicer.kind === "date_range" ? "date" : "number";
  const toInput = (v: string | number | null) => (v === null ? "" : String(v).slice(0, type === "date" ? 10 : undefined));
  return (
    <div className="flex items-center gap-1 text-xs" role="group" aria-label={`${slicer.label} range`}>
      <span className="font-medium">{slicer.label}</span>
      <Input
        type={type}
        aria-label={`${slicer.label} from`}
        className="h-8 w-[8.5rem] text-xs"
        value={from}
        min={toInput(slicer.min)}
        max={toInput(slicer.max)}
        placeholder={toInput(slicer.min)}
        onChange={(e) => onChange(e.target.value, to)}
      />
      <span className="text-subtle-foreground">to</span>
      <Input
        type={type}
        aria-label={`${slicer.label} to`}
        className="h-8 w-[8.5rem] text-xs"
        value={to}
        min={toInput(slicer.min)}
        max={toInput(slicer.max)}
        placeholder={toInput(slicer.max)}
        onChange={(e) => onChange(from, e.target.value)}
      />
    </div>
  );
}

// ---------------------------------------------------------------- charts

function BreakdownBars({
  result,
  selected,
  onSelect,
  showShare = false,
}: {
  result: AnalysisResultData;
  selected: string | null;
  onSelect: (value: string) => void;
  showShare?: boolean;
}) {
  const label = result.columns.find((c) => c.type !== "numeric" && c.type !== "integer");
  const value = result.columns.find((c) => c.type === "numeric" || c.type === "integer");
  if (!label || !value || result.rows.length === 0) return <p className="py-8 text-center text-xs text-muted-foreground">No data for the current filters.</p>;
  const rows = result.rows.map((row) => ({ key: String(row[label.name]), value: Number(row[value.name]) || 0 }));
  const max = Math.max(...rows.map((r) => Math.abs(r.value)), 1);
  const total = rows.reduce((sum, r) => sum + r.value, 0);
  return (
    <ul className="space-y-1.5" aria-label="Click a bar to filter the other charts">
      {rows.map((row) => {
        const active = selected === row.key;
        const dimmed = selected !== null && !active;
        return (
          <li key={row.key}>
            <button
              type="button"
              aria-pressed={active}
              onClick={() => onSelect(row.key)}
              className={cn(
                "grid w-full grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-2 rounded px-1 py-0.5 text-left text-xs hover:bg-surface-muted focus-visible:outline-2 focus-visible:outline-accent",
                dimmed && "opacity-40",
              )}
            >
              <span className="truncate" title={row.key}>{row.key}</span>
              <span className="h-3.5 overflow-hidden rounded-sm bg-surface-muted">
                <span className={cn("block h-full rounded-sm", active ? "bg-accent" : "bg-accent/70")} style={{ width: `${(Math.abs(row.value) / max) * 100}%` }} />
              </span>
              <span className="tabular-nums text-muted-foreground">
                {fmt(row.value, { compact: true })}
                {showShare && total > 0 ? ` · ${((row.value / total) * 100).toFixed(1)}%` : ""}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function RecommendedChart({
  datasetId,
  rec,
  filters,
  cross,
  onCrossFilter,
}: {
  datasetId: string;
  rec: ChartRecommendation;
  filters: DashboardFilter[];
  cross: CrossFilter;
  onCrossFilter: (column: string, value: string) => void;
}) {
  const [granularity, setGranularity] = React.useState<DashboardTimeGranularity | null>(null);
  const [result, setResult] = React.useState<AnalysisResultData | null>(null);
  const [sql, setSql] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [showSql, setShowSql] = React.useState(false);
  const isSource = cross !== null && cross.column === rec.cross_filter_column;

  // Power BI-style cross-filtering: a selection filters every OTHER visual;
  // the source visual keeps all its bars and highlights the selection.
  const effective = React.useMemo(
    () => [
      ...filters,
      ...(cross && !isSource ? [{ column: cross.column, operator: "in" as const, value: [cross.value] }] : []),
    ],
    [filters, cross, isSource],
  );
  const widget = React.useMemo(
    () => ({ ...rec.widget, time_granularity: granularity ?? rec.widget.time_granularity }),
    [rec.widget, granularity],
  );

  // Re-query only when the filter CONTENT changes: a cross-filter click
  // rebuilds the array for every chart, but the source chart's filters are
  // unchanged and must not trigger a redundant query.
  const effectiveKey = JSON.stringify(effective);
  React.useEffect(() => {
    let alive = true;
    setError(null);
    api
      .previewDashboardWidget(datasetId, widget, JSON.parse(effectiveKey) as DashboardFilter[])
      .then((preview) => {
        if (!alive) return;
        setResult(preview.analysis.result);
        setSql(executedSql(preview.analysis.sql));
      })
      .catch((e) => alive && setError(e instanceof ApiError ? e.friendlyMessage : "This chart could not be loaded."));
    return () => {
      alive = false;
    };
  }, [datasetId, widget, effectiveKey]);

  const interactive = rec.cross_filter_column !== null && (rec.widget.widget_type === "bar" || rec.widget.widget_type === "donut");

  return (
    <figure className="flex min-w-0 flex-col rounded-panel border border-border bg-surface p-4 shadow-panel">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <figcaption className="text-sm font-semibold tracking-tight">{rec.title}</figcaption>
          <p className="mt-0.5 flex items-start gap-1 text-[11px] leading-4 text-muted-foreground">
            <Info className="mt-px size-3 shrink-0" aria-hidden />
            <span>{rec.rationale}</span>
          </p>
        </div>
        <div className="flex items-center gap-1">
          {rec.drill_column ? (
            <label className="sr-only" htmlFor={`gran-${rec.id}`}>Time granularity for {rec.title}</label>
          ) : null}
          {rec.drill_column ? (
            <select
              id={`gran-${rec.id}`}
              className="h-7 rounded-control border border-border bg-surface px-1.5 text-[11px]"
              value={granularity ?? rec.widget.time_granularity ?? "month"}
              onChange={(e) => setGranularity(e.target.value as DashboardTimeGranularity)}
              title="Drill up or down in time"
            >
              {GRANULARITIES.map((g) => (
                <option key={g} value={g}>
                  By {g}
                </option>
              ))}
            </select>
          ) : null}
          <Button size="icon" variant="ghost" className="size-7" aria-label={`Show SQL for ${rec.title}`} aria-pressed={showSql} onClick={() => setShowSql((v) => !v)} disabled={!sql}>
            <Code2 className="size-3.5" aria-hidden />
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className="size-7"
            aria-label={`Export ${rec.title} as CSV`}
            disabled={!result}
            onClick={() => result && download(`${rec.id}.csv`, toCsv(result))}
          >
            <Download className="size-3.5" aria-hidden />
          </Button>
        </div>
      </div>
      {effective.length > 0 ? (
        <p className="mt-1 text-[11px] text-subtle-foreground">Filtered: {effective.map(describe).join(" · ")}</p>
      ) : null}
      <div className="mt-3 min-h-[220px] flex-1">
        {error ? (
          <ErrorState description={error} />
        ) : !result ? (
          <Skeleton className="h-[220px] w-full" />
        ) : interactive ? (
          <BreakdownBars
            result={result}
            selected={isSource ? cross!.value : null}
            onSelect={(value) => onCrossFilter(rec.cross_filter_column!, value)}
            showShare={rec.kind === "share"}
          />
        ) : (
          <VisualizationRenderer type={rec.widget.widget_type === "donut" ? "donut" : rec.widget.widget_type === "line" ? "line" : "bar"} result={result} />
        )}
      </div>
      {showSql && sql ? <SQLPanel sql={sql} validated title="Validated, read-only query" className="mt-3" /> : null}
    </figure>
  );
}

// -------------------------------------------------------------- insights

function InsightCard({ insight }: { insight: EvidenceInsight }) {
  const e = insight.evidence;
  return (
    <article className="rounded-panel border border-border bg-surface p-4 shadow-panel">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm leading-6">{insight.statement}</p>
        <Badge variant={insight.confidence >= 0.85 ? "success" : "outline"} className="shrink-0">
          {Math.round(insight.confidence * 100)}%
        </Badge>
      </div>
      <dl className="mt-3 grid gap-x-4 gap-y-1 text-[11px] sm:grid-cols-2">
        {e.metric ? (<><dt className="text-subtle-foreground">Metric</dt><dd className="font-mono">{e.aggregation ? `${e.aggregation}(${e.metric})` : e.metric}</dd></>) : null}
        {e.period ? (<><dt className="text-subtle-foreground">Period</dt><dd>{e.period}</dd></>) : null}
        <dt className="text-subtle-foreground">Filters</dt>
        <dd>{e.filter_context.length ? e.filter_context.join(" · ") : "None (all rows)"}</dd>
        {e.source_columns.length ? (<><dt className="text-subtle-foreground">Columns</dt><dd className="font-mono">{e.source_columns.join(", ")}</dd></>) : null}
        <dt className="text-subtle-foreground">Calculation</dt>
        <dd>{e.calculation}</dd>
      </dl>
      {insight.caveats.length ? (
        <p className="mt-2 text-[11px] leading-4 text-muted-foreground">{insight.caveats.join(" ")}</p>
      ) : null}
      {e.sql ? (
        <details className="mt-2 text-[11px]">
          <summary className="cursor-pointer text-accent">Show the query behind this</summary>
          <SQLPanel sql={e.sql} validated title="Validated, read-only query" className="mt-2" />
        </details>
      ) : null}
    </article>
  );
}

// ------------------------------------------------------------------- main

export function DatasetDashboard({ datasetId, datasetName }: { datasetId: string; datasetName: string }) {
  const router = useRouter();
  const [overview, setOverview] = React.useState<DatasetOverviewResponse | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [categories, setCategories] = React.useState<Record<string, string[]>>({});
  const [ranges, setRanges] = React.useState<Record<string, [string, string]>>({});
  const [cross, setCross] = React.useState<CrossFilter>(null);
  const [saving, setSaving] = React.useState(false);
  const [saveError, setSaveError] = React.useState<string | null>(null);
  const [rangeError, setRangeError] = React.useState<string | null>(null);
  // Slicer and chart layout come from the unfiltered overview, so applying a
  // filter never removes the controls used to undo it.
  const [layout, setLayout] = React.useState<DatasetOverviewResponse | null>(null);

  const slicerFilters = React.useMemo<DashboardFilter[]>(() => {
    const out: DashboardFilter[] = [];
    for (const [column, values] of Object.entries(categories)) {
      if (values.length) out.push({ column, operator: "in", value: values });
    }
    for (const [column, [from, to]] of Object.entries(ranges)) {
      const slicer = layout?.slicers.find((s) => s.column === column);
      const cast = (v: string) => (slicer?.kind === "numeric_range" ? Number(v) : v);
      if (from) out.push({ column, operator: "gte", value: cast(from) });
      if (to) out.push({ column, operator: "lte", value: cast(to) });
    }
    return out;
  }, [categories, ranges, layout]);

  const insightFilters = React.useMemo(
    () => [...slicerFilters, ...(cross ? [{ column: cross.column, operator: "in" as const, value: [cross.value] }] : [])],
    [slicerFilters, cross],
  );

  React.useEffect(() => {
    let alive = true;
    setLoading(true);
    setError(null);
    const timer = window.setTimeout(() => {
      api
        .getDatasetOverview(datasetId, insightFilters)
        .then((response) => {
          if (!alive) return;
          setOverview(response);
          setLayout((current) => current ?? response);
        })
        .catch((e) => alive && setError(e instanceof ApiError ? e.friendlyMessage : "The dashboard could not be loaded."))
        .finally(() => alive && setLoading(false));
    }, 250);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [datasetId, insightFilters]);

  function setRange(slicer: OverviewSlicer, from: string, to: string) {
    if (from && to && (slicer.kind === "numeric_range" ? Number(from) > Number(to) : from > to)) {
      setRangeError(`${slicer.label}: the start must not be after the end.`);
      return;
    }
    setRangeError(null);
    setRanges((prev) => ({ ...prev, [slicer.column]: [from, to] }));
  }

  function reset() {
    setCategories({});
    setRanges({});
    setCross(null);
    setRangeError(null);
  }

  async function saveAsBoard() {
    if (!layout) return;
    setSaving(true);
    setSaveError(null);
    try {
      const board = await api.createDashboard({
        dataset_id: datasetId,
        name: `${datasetName} overview`,
        description: "Generated from Souly's column meaning and profile.",
        filters: slicerFilters,
      });
      for (const [index, rec] of layout.recommendations.entries()) {
        await api.createDashboardWidget(board.id, {
          widget: { ...rec.widget, title: rec.title, dataset_id: undefined },
          position_x: (index % 2) * 6,
          position_y: Math.floor(index / 2) * 4,
          width: 6,
          height: 4,
        });
      }
      router.push(`/dashboard/${board.id}`);
    } catch (e) {
      setSaveError(e instanceof ApiError ? e.friendlyMessage : "The board could not be created.");
    } finally {
      setSaving(false);
    }
  }

  if (error && !overview) return <ErrorState description={error} />;
  if (!overview || !layout) {
    return (
      <div className="space-y-4" aria-busy="true">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
          {Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-20" />)}
        </div>
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-72" />
          <Skeleton className="h-72" />
        </div>
      </div>
    );
  }

  const k = overview.kpis;
  const filtered = insightFilters.length > 0;
  const qualityTone = k.quality_band === "good" ? "text-success" : k.quality_band === "fair" ? "text-warning" : "text-destructive";
  // Eight fixed slots: records + up to two measure totals, then the trust
  // signals (quality, missing, duplicates, detection confidence, roles).
  const records = overview.metric_kpis.find((m) => m.column === "*");
  const measureKpis = overview.metric_kpis.filter((m) => m.column !== "*").slice(0, 2);
  const kpiCards: { label: string; value: string; hint?: string; tone?: string }[] = [
    {
      label: records?.label ?? "Records",
      value: records ? metricValue(records) : fmt(k.rows),
      hint: `${fmt(k.columns)} columns${filtered ? " · filtered" : ""}`,
    },
    ...measureKpis.map((m) => ({
      label: `${m.aggregation === "avg" ? "Avg." : "Total"} ${m.label.toLowerCase()}`,
      value: metricValue(m),
      hint: filtered ? "Filtered" : undefined,
    })),
    { label: "Quality score", value: k.quality_score === null ? "—" : `${Math.round(k.quality_score)}`, hint: k.quality_band ?? undefined, tone: qualityTone },
    { label: "Missing data", value: fmt(k.missing_pct, { pct: true }) },
    { label: "Duplicates", value: fmt(k.duplicate_pct, { pct: true }) },
    { label: "Detection confidence", value: k.detection_confidence === null ? "—" : `${Math.round(k.detection_confidence * 100)}%`, hint: k.needs_review ? `${k.needs_review} to review` : undefined },
    { label: "Dimensions · Measures", value: `${k.dimensions} · ${k.measures}` },
  ];

  return (
    <section aria-labelledby="dataset-dashboard-heading" className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 id="dataset-dashboard-heading" className="flex items-center gap-2 text-section font-semibold tracking-[-0.02em]">
            <LayoutDashboard className="size-4 text-accent" aria-hidden /> Dataset dashboard
          </h2>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">
            Charts are chosen from what each column means and how its values are distributed. Every number comes from a
            validated, read-only query; click any bar to filter the other charts.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {loading ? <span className="text-[11px] text-subtle-foreground" role="status">Updating…</span> : null}
          <Button size="sm" variant="outline" onClick={() => void saveAsBoard()} loading={saving} disabled={!layout.recommendations.length}>
            Save as board
          </Button>
        </div>
      </div>

      {/* Slicers */}
      <div className="flex flex-wrap items-center gap-2 rounded-panel border border-border bg-surface-muted/40 p-2.5" role="toolbar" aria-label="Dashboard filters">
        <Filter className="size-3.5 text-subtle-foreground" aria-hidden />
        {layout.slicers.length === 0 ? <span className="text-xs text-muted-foreground">No filterable columns detected.</span> : null}
        {layout.slicers.map((slicer) =>
          slicer.kind === "category" ? (
            <CategorySlicer
              key={slicer.column}
              slicer={slicer}
              selected={categories[slicer.column] ?? []}
              onChange={(values) => setCategories((prev) => ({ ...prev, [slicer.column]: values }))}
            />
          ) : (
            <RangeSlicer
              key={slicer.column}
              slicer={slicer}
              from={ranges[slicer.column]?.[0] ?? ""}
              to={ranges[slicer.column]?.[1] ?? ""}
              onChange={(from, to) => setRange(slicer, from, to)}
            />
          ),
        )}
        {filtered ? (
          <Button size="sm" variant="ghost" onClick={reset} className="ml-auto">
            <RotateCcw className="size-3.5" aria-hidden /> Reset filters
          </Button>
        ) : null}
      </div>
      {rangeError ? <Alert tone="warning">{rangeError}</Alert> : null}
      {cross ? (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-muted-foreground">Cross-filter:</span>
          <button
            type="button"
            onClick={() => setCross(null)}
            className="inline-flex items-center gap-1 rounded-full bg-accent-muted px-2 py-0.5 text-accent-muted-foreground"
            aria-label={`Remove cross-filter ${cross.column} is ${cross.value}`}
          >
            {cross.column} is {cross.value} <X className="size-3" aria-hidden />
          </button>
        </div>
      ) : null}
      {saveError ? <Alert tone="error">{saveError}</Alert> : null}
      {error ? <Alert tone="error">{error}</Alert> : null}

      {/* KPIs */}
      <dl className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8" aria-label="Key figures">
        {kpiCards.slice(0, 8).map((card) => (
          <div key={card.label} className="rounded-panel border border-border bg-surface p-3 shadow-panel">
            <dt className="text-[10px] font-semibold uppercase tracking-[0.08em] text-subtle-foreground">{card.label}</dt>
            <dd className={cn("mt-1 text-xl font-semibold tabular-nums tracking-tight", card.tone)}>{card.value}</dd>
            {card.hint ? <dd className="text-[11px] text-muted-foreground">{card.hint}</dd> : null}
          </div>
        ))}
      </dl>

      {/* Charts */}
      {layout.recommendations.length ? (
        <div className="grid gap-4 lg:grid-cols-2">
          {layout.recommendations.map((rec) => (
            <RecommendedChart
              key={rec.id}
              datasetId={datasetId}
              rec={rec}
              filters={slicerFilters}
              cross={cross}
              onCrossFilter={(column, value) =>
                setCross((current) => (current && current.column === column && current.value === value ? null : { column, value }))
              }
            />
          ))}
        </div>
      ) : (
        <EmptyState icon={<BarChart3 className="size-5" aria-hidden />} title="No charts recommended yet" description={layout.notes.join(" ") || "Review column meanings to unlock charts."} />
      )}
      {layout.notes.length && layout.recommendations.length ? (
        <p className="text-[11px] text-muted-foreground">{layout.notes.join(" ")}</p>
      ) : null}

      {/* Insights */}
      <section aria-labelledby="evidence-insights-heading" className="space-y-3">
        <div className="flex items-center gap-2">
          <Activity className="size-4 text-accent" aria-hidden />
          <h3 id="evidence-insights-heading" className="text-sm font-semibold">Evidence-backed insights</h3>
          <Badge variant="outline">
            <ShieldCheck aria-hidden /> Computed from your data
          </Badge>
        </div>
        {overview.insights.length ? (
          <div className="grid gap-3 lg:grid-cols-2">
            {overview.insights.map((insight) => <InsightCard key={insight.id} insight={insight} />)}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">
            No statement met the evidence bar for the current filters (for example, too few periods or no clear driver).
          </p>
        )}
      </section>

      {/* Data quality */}
      <section aria-labelledby="quality-heading" className="space-y-3">
        <h3 id="quality-heading" className="text-sm font-semibold">Data quality</h3>
        <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
          <div className="rounded-panel border border-border bg-surface p-4 shadow-panel">
            <p className="text-xs font-medium">Column completeness</p>
            <ul className="mt-3 space-y-1.5">
              {overview.quality.columns.slice(0, 12).map((column) => (
                <li key={column.name} className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-2 text-xs">
                  <span className="truncate font-mono" title={column.name}>{column.name}</span>
                  <span className="h-2.5 overflow-hidden rounded-full bg-surface-muted" aria-hidden>
                    <span
                      className={cn("block h-full rounded-full", column.completeness_pct >= 95 ? "bg-success" : column.completeness_pct >= 70 ? "bg-warning" : "bg-destructive")}
                      style={{ width: `${column.completeness_pct}%` }}
                    />
                  </span>
                  <span className="tabular-nums text-muted-foreground">
                    {column.completeness_pct.toFixed(1)}%
                    {column.invalid_count ? ` · ${formatInteger(column.invalid_count)} invalid` : ""}
                    {column.outlier_count ? ` · ${formatInteger(column.outlier_count)} outliers` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </div>
          <div className="space-y-3 rounded-panel border border-border bg-surface p-4 text-xs shadow-panel">
            <p className="font-medium">Column types</p>
            <div className="flex h-3 overflow-hidden rounded-full" aria-hidden>
              {Object.entries(overview.quality.type_distribution).map(([family, count], i) =>
                count ? (
                  <span key={family} className={["bg-accent", "bg-info", "bg-success", "bg-warning"][i % 4]} style={{ flexGrow: count }} />
                ) : null,
              )}
            </div>
            <ul className="space-y-1">
              {Object.entries(overview.quality.type_distribution).map(([family, count]) => (
                <li key={family} className="flex justify-between"><span className="capitalize">{family}</span><span className="tabular-nums">{count}</span></li>
              ))}
            </ul>
            <p>
              <span className="font-medium">{formatInteger(overview.quality.duplicate_rows)}</span> duplicate rows (
              {overview.quality.duplicate_pct.toFixed(1)}%)
            </p>
            <p className="leading-4 text-subtle-foreground">{overview.quality.score_formula}</p>
          </div>
        </div>
      </section>
    </section>
  );
}
