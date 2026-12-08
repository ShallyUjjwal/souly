"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  Code2,
  Copy,
  Database,
  Download,
  Filter,
  LayoutGrid,
  LineChart,
  Loader2,
  PieChart,
  Plus,
  RefreshCw,
  Save,
  Sparkles,
  Table2,
  X,
} from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type {
  AnalysisResponse,
  ColumnProfile,
  DashboardFilter,
  DashboardFilterOperator,
  DashboardSummary,
  DashboardWidgetPreview,
  DashboardWidgetSpec,
  Dataset,
  DatasetProfileData,
  VisualizationType,
} from "@/lib/types";
import { executedSql } from "@/lib/types";
import { parseFilterValue } from "@/lib/filter-values";
import { formatCompact, formatInteger } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/overlays";
import { SearchInput } from "@/components/ui/search-input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { SQLPanel } from "@/components/ui/sql-panel";
import { Tooltip } from "@/components/ui/tooltip";
import { ChartContainer } from "@/components/charts/chart-container";
import { VisualizationRenderer } from "@/components/charts/renderer";
import { InsightList, flattenInsights } from "@/components/insights/insight-components";
import { cn } from "@/lib/utils";

type ExploreChartType =
  | "kpi"
  | "bar"
  | "horizontal_bar"
  | "line"
  | "area"
  | "pie"
  | "donut"
  | "table";

const CHART_OPTIONS: {
  value: ExploreChartType;
  label: string;
  icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
}[] = [
  { value: "kpi", label: "KPI", icon: Sparkles },
  { value: "bar", label: "Bar", icon: BarChart3 },
  { value: "horizontal_bar", label: "Horizontal bar", icon: BarChart3 },
  { value: "line", label: "Line", icon: LineChart },
  { value: "area", label: "Area", icon: LineChart },
  { value: "pie", label: "Pie", icon: PieChart },
  { value: "donut", label: "Donut", icon: PieChart },
  { value: "table", label: "Table", icon: Table2 },
];

const AGGREGATIONS: { value: DashboardWidgetSpec["aggregation"]; label: string }[] = [
  { value: "sum", label: "Sum" },
  { value: "avg", label: "Average" },
  { value: "count", label: "Count" },
  { value: "count_distinct", label: "Distinct count" },
  { value: "min", label: "Minimum" },
  { value: "max", label: "Maximum" },
];

const FILTER_OPERATORS: { value: DashboardFilterOperator; label: string }[] = [
  { value: "eq", label: "equals" },
  { value: "neq", label: "does not equal" },
  { value: "gt", label: "greater than" },
  { value: "gte", label: "at least" },
  { value: "lt", label: "less than" },
  { value: "lte", label: "at most" },
  { value: "is_null", label: "is empty" },
  { value: "not_null", label: "is not empty" },
];

const NUMERIC_TYPES = new Set(["integer", "float", "numeric", "decimal", "bigint"]);
const DATE_TYPES = new Set(["date", "datetime"]);
const MEASURE_ROLES = new Set(["likely_measure"]);
const IDENTIFIER_ROLES = new Set(["likely_identifier"]);

function isDate(column: ColumnProfile): boolean {
  return DATE_TYPES.has(column.type);
}

function isMeasure(column: ColumnProfile): boolean {
  if (IDENTIFIER_ROLES.has(column.role)) return false;
  return NUMERIC_TYPES.has(column.type) && (MEASURE_ROLES.has(column.role) || !column.name.toLowerCase().endsWith("_id"));
}

function isDimension(column: ColumnProfile): boolean {
  return !isMeasure(column);
}

function specForType(
  chartType: ExploreChartType,
): DashboardWidgetSpec["widget_type"] {
  return chartType === "horizontal_bar" ? "bar" : chartType;
}

function vizForChart(
  chartType: ExploreChartType,
  fallback: VisualizationType | undefined,
): VisualizationType {
  return chartType === "horizontal_bar" ? "horizontal_bar" : (chartType as VisualizationType) ?? fallback ?? "table";
}

function friendly(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.friendlyMessage : fallback;
}

function csvForResult(result: { columns: { name: string }[]; rows: Record<string, unknown>[] }): string {
  const escape = (value: unknown) => {
    if (value === null || value === undefined) return "";
    const text = String(value);
    return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  return [
    result.columns.map((column) => escape(column.name)).join(","),
    ...result.rows.map((row) => result.columns.map((column) => escape(row[column.name])).join(",")),
  ].join("\n");
}

function FieldButton({
  column,
  active,
  onSelect,
  kind,
}: {
  column: ColumnProfile;
  active: boolean;
  onSelect: () => void;
  kind: "dimension" | "measure";
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={cn(
        "flex w-full items-center gap-2 rounded-control px-2 py-1.5 text-left transition-colors",
        active ? "bg-accent-muted text-accent-muted-foreground" : "hover:bg-surface-muted",
      )}
    >
      {isDate(column) ? (
        <span className="font-mono text-[9px] font-semibold uppercase text-subtle-foreground">D</span>
      ) : kind === "measure" ? (
        <span className="font-mono text-[9px] font-semibold uppercase text-subtle-foreground">#</span>
      ) : (
        <span className="font-mono text-[9px] font-semibold uppercase text-subtle-foreground">A</span>
      )}
      <span className="min-w-0 flex-1 truncate font-mono text-[11px]">{column.name}</span>
      <span className="shrink-0 text-[9px] uppercase tracking-wide text-subtle-foreground">{column.type}</span>
    </button>
  );
}

export function ExploreWorkspace({
  initialDatasetId,
  onDatasetChange,
}: {
  initialDatasetId?: string;
  onDatasetChange?: (id: string) => void;
}) {
  const router = useRouter();
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [datasetId, setDatasetId] = React.useState(initialDatasetId ?? "");
  const [profile, setProfile] = React.useState<DatasetProfileData | null>(null);
  const [profileLoading, setProfileLoading] = React.useState(false);
  const [loadError, setLoadError] = React.useState<string | null>(null);

  const [chartType, setChartType] = React.useState<ExploreChartType>("bar");
  const [title, setTitle] = React.useState("");
  const [metric, setMetric] = React.useState("*");
  const [aggregation, setAggregation] = React.useState<DashboardWidgetSpec["aggregation"]>("sum");
  const [groupBy, setGroupBy] = React.useState("");
  const [sort, setSort] = React.useState<"asc" | "desc">("desc");
  const [limit, setLimit] = React.useState(20);
  const [filters, setFilters] = React.useState<DashboardFilter[]>([]);
  const [filterColumn, setFilterColumn] = React.useState("");
  const [filterOperator, setFilterOperator] = React.useState<DashboardFilterOperator>("eq");
  const [filterValue, setFilterValue] = React.useState("");
  const [filterError, setFilterError] = React.useState<string | null>(null);
  const [fieldQuery, setFieldQuery] = React.useState("");

  const [preview, setPreview] = React.useState<DashboardWidgetPreview | null>(null);
  const [running, setRunning] = React.useState(false);
  const [queryError, setQueryError] = React.useState<string | null>(null);
  const [runKey, setRunKey] = React.useState(0);
  const [showSql, setShowSql] = React.useState(false);

  const [saveOpen, setSaveOpen] = React.useState(false);
  const [boards, setBoards] = React.useState<DashboardSummary[] | null>(null);
  const [saveTarget, setSaveTarget] = React.useState("");
  const [saveName, setSaveName] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const [saveError, setSaveError] = React.useState<string | null>(null);
  const [notice, setNotice] = React.useState<string | null>(null);

  const [question, setQuestion] = React.useState("");
  const [asking, setAsking] = React.useState(false);
  const [aiError, setAiError] = React.useState<string | null>(null);
  const [aiAnalysis, setAiAnalysis] = React.useState<AnalysisResponse | null>(null);

  React.useEffect(() => {
    let alive = true;
    api
      .listDatasets()
      .then((list) => {
        if (!alive) return;
        setDatasets(list);
        const ready = list.filter((dataset) => dataset.status === "ready");
        if (!initialDatasetId && ready.length > 0) {
          setDatasetId(ready[0].id);
        }
      })
      .catch((error) => {
        if (alive) setLoadError(friendly(error, "Datasets could not be loaded."));
      });
    return () => {
      alive = false;
    };
  }, [initialDatasetId]);

  const dataset = React.useMemo(
    () => datasets?.find((item) => item.id === datasetId),
    [datasets, datasetId],
  );

  React.useEffect(() => {
    if (!datasetId) return;
    let alive = true;
    setProfile(null);
    setProfileLoading(true);
    setLoadError(null);
    setQueryError(null);
    setPreview(null);
    setBoards(null);
    setSaveTarget("");
    setAiAnalysis(null);
    api
      .getDatasetProfile(datasetId)
      .then((response) => {
        if (!alive) return;
        const next = response.profile;
        setProfile(next);
        const measures = next.column_profiles.filter(isMeasure);
        const dimensions = next.column_profiles.filter(isDimension);
        const dates = dimensions.filter(isDate);
        setMetric(measures[0]?.name ?? "*");
        setAggregation(measures.length > 0 ? "sum" : "count");
        setGroupBy(dates[0]?.name ?? dimensions[0]?.name ?? "");
        setChartType(dates.length > 0 ? "line" : dimensions.length > 0 ? "bar" : "kpi");
        setTitle("");
        setFilters([]);
        setFilterColumn(dimensions[0]?.name ?? "");
        setFilterOperator("eq");
        setFilterValue("");
        setShowSql(false);
      })
      .catch((error) => {
        if (alive) setLoadError(friendly(error, "This dataset profile could not be loaded."));
      })
      .finally(() => {
        if (alive) setProfileLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [datasetId]);

  const columns = React.useMemo(() => profile?.column_profiles ?? [], [profile]);
  const measures = React.useMemo(() => columns.filter(isMeasure), [columns]);
  const dimensions = React.useMemo(() => columns.filter(isDimension), [columns]);
  const dates = React.useMemo(() => dimensions.filter(isDate), [dimensions]);
  const groupColumn = columns.find((column) => column.name === groupBy);
  const filteredDimensions = dimensions.filter((column) =>
    column.name.toLowerCase().includes(fieldQuery.trim().toLowerCase()),
  );
  const filteredMeasures = measures.filter((column) =>
    column.name.toLowerCase().includes(fieldQuery.trim().toLowerCase()),
  );

  const resolvedTitle = React.useMemo(() => {
    if (title.trim()) return title.trim();
    const metricLabel = metric === "*" ? "rows" : metric.replaceAll("_", " ");
    if (chartType === "kpi") return `${aggregation.replaceAll("_", " ")} of ${metricLabel}`;
    return groupBy
      ? `${aggregation.replaceAll("_", " ")} of ${metricLabel} by ${groupBy.replaceAll("_", " ")}`
      : `${aggregation.replaceAll("_", " ")} of ${metricLabel}`;
  }, [aggregation, chartType, groupBy, metric, title]);

  const spec = React.useMemo<DashboardWidgetSpec>(
    () => ({
      widget_type: specForType(chartType),
      title: resolvedTitle,
      metric,
      aggregation: metric === "*" ? "count" : aggregation,
      dimension: chartType === "kpi" ? null : groupColumn && !isDate(groupColumn) ? groupBy : null,
      time_column: chartType === "kpi" ? null : groupColumn && isDate(groupColumn) ? groupBy : null,
      time_granularity: "month",
      filters,
      chart_configuration: {
        sort,
        // A top-N cap on a time axis silently drops later periods; let the
        // backend's time-series default (200 buckets) apply instead.
        limit: groupColumn && isDate(groupColumn) ? undefined : limit,
        show_legend: true,
        stacked: false,
        orientation: chartType === "horizontal_bar" ? "horizontal" : "vertical",
      },
    }),
    [aggregation, chartType, filters, groupBy, groupColumn, limit, metric, resolvedTitle, sort],
  );

  const canRun =
    Boolean(dataset) &&
    Boolean(profile) &&
    (chartType === "kpi" || chartType === "table" || Boolean(groupBy));

  React.useEffect(() => {
    if (!datasetId || !canRun || !profile) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      setRunning(true);
      setQueryError(null);
      api
        .previewDashboardWidget(datasetId, spec)
        .then((response) => {
          if (alive) setPreview(response);
        })
        .catch((error) => {
          if (alive) {
            setPreview(null);
            setQueryError(friendly(error, "This exploration could not be validated or executed."));
          }
        })
        .finally(() => {
          if (alive) setRunning(false);
        });
    }, 420);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
    // runKey is an explicit refresh trigger for retrying the same specification.
  }, [canRun, datasetId, profile, runKey, spec]);

  function chooseDataset(nextId: string) {
    setDatasetId(nextId);
    onDatasetChange?.(nextId);
  }

  function addFilter() {
    if (!filterColumn) return;
    // Numeric/boolean columns need typed values; the backend rejects strings.
    const columnType = columns.find((column) => column.name === filterColumn)?.type ?? "string";
    const parsed = parseFilterValue(filterValue, columnType, filterOperator);
    if (!parsed.ok) {
      setFilterError(parsed.error);
      return;
    }
    setFilterError(null);
    setFilters((current) => [
      ...current.filter(
        (filter) => !(filter.column === filterColumn && filter.operator === filterOperator),
      ),
      { column: filterColumn, operator: filterOperator, value: parsed.value },
    ]);
    setFilterValue("");
  }

  function exportCsv() {
    const result = preview?.analysis.result;
    if (!result) return;
    const blob = new Blob([csvForResult(result)], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${resolvedTitle.replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "") || "exploration"}.csv`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
    setNotice("CSV downloaded from the verified result");
  }

  async function openSave() {
    if (!dataset) return;
    setSaveOpen(true);
    setSaveError(null);
    setSaveName(resolvedTitle);
    if (boards !== null) return;
    try {
      const list = await api.listDashboards(dataset.id);
      setBoards(list);
      setSaveTarget(list[0]?.id ?? "__new__");
    } catch (error) {
      setBoards([]);
      setSaveTarget("__new__");
      setSaveError(friendly(error, "Dashboards could not be loaded. You can still create a new one."));
    }
  }

  async function saveToDashboard() {
    if (!dataset || saving) return;
    setSaving(true);
    setSaveError(null);
    try {
      let boardId = saveTarget;
      if (!boardId || boardId === "__new__") {
        const board = await api.createDashboard({
          dataset_id: dataset.id,
          name: saveName.trim() || `${dataset.name} exploration`,
        });
        boardId = board.id;
      }
      await api.createDashboardWidget(boardId, {
        widget: { ...spec, title: saveName.trim() || resolvedTitle },
        position_x: 0,
        position_y: 0,
        width: chartType === "kpi" ? 3 : 6,
        height: chartType === "kpi" ? 2 : 4,
      });
      router.push(`/dashboard/${boardId}`);
    } catch (error) {
      setSaveError(friendly(error, "This exploration could not be saved to a dashboard."));
      setSaving(false);
    }
  }

  async function askSouly(nextQuestion?: string) {
    const prompt = (nextQuestion ?? question).trim();
    if (!dataset || !prompt || asking) return;
    setQuestion("");
    setAsking(true);
    setAiError(null);
    try {
      const analysis = await api.queryAnalysis(dataset.id, prompt);
      setAiAnalysis(analysis);
    } catch (error) {
      setAiError(friendly(error, "Souly could not answer that question."));
    } finally {
      setAsking(false);
    }
  }

  const suggestions = React.useMemo(() => {
    const metricName = measures[0]?.name ?? "rows";
    const dimensionName = dimensions.find((column) => !isDate(column))?.name;
    const dateName = dates[0]?.name;
    return [
      `What is total ${metricName.replaceAll("_", " ")}?`,
      dimensionName
        ? `Which ${dimensionName.replaceAll("_", " ")} has the highest ${metricName.replaceAll("_", " ")}?`
        : null,
      dateName
        ? `How has ${metricName.replaceAll("_", " ")} changed over ${dateName.replaceAll("_", " ")}?`
        : null,
    ].filter((value): value is string => Boolean(value));
  }, [dates, dimensions, measures]);

  if (datasets === null && !loadError) {
    return (
      <div className="mx-auto w-full max-w-[1500px] px-5 py-8 lg:px-8">
        <Skeleton className="h-16 w-full rounded-panel" />
        <div className="mt-4 grid gap-4 xl:grid-cols-[250px_minmax(0,1fr)_340px]">
          <Skeleton className="h-[520px] rounded-panel" />
          <Skeleton className="h-[520px] rounded-panel" />
          <Skeleton className="h-[520px] rounded-panel" />
        </div>
      </div>
    );
  }

  if (loadError && datasets === null) {
    return (
      <div className="mx-auto w-full max-w-3xl px-5 py-16">
        <ErrorState description={loadError} onRetry={() => window.location.reload()} />
      </div>
    );
  }

  const readyDatasets = (datasets ?? []).filter((item) => item.status === "ready");

  if (readyDatasets.length === 0) {
    return (
      <div className="mx-auto w-full max-w-3xl px-5 py-16">
        <EmptyState
          icon={<Database aria-hidden />}
          title="Explore needs a ready dataset"
          description="Upload a CSV or Excel file, finish schema review, and Souly can begin building verified visual explorations."
          action={
            <Link href="/datasets">
              <Button>Go to Data</Button>
            </Link>
          }
        />
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-[1500px] px-4 pb-10 pt-4 sm:px-6 lg:px-8">
      <header className="flex flex-wrap items-center gap-3 border-b border-border pb-3">
        <div className="min-w-0">
          <p className="text-[10px] font-medium uppercase tracking-[0.12em] text-subtle-foreground">
            Explore
          </p>
          <div className="mt-0.5 flex min-w-0 items-center gap-2">
            <h1 className="truncate text-lg font-semibold tracking-[-0.03em]">
              {dataset?.name ?? "Select a dataset"}
            </h1>
            {dataset ? (
              <span className="rounded-full border border-border bg-surface-muted px-2 py-0.5 text-[10px] text-muted-foreground">
                {formatInteger(dataset.row_count)} rows
              </span>
            ) : null}
          </div>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          <Select
            aria-label="Explore dataset"
            value={datasetId}
            onChange={(event) => chooseDataset(event.target.value)}
            wrapperClassName="w-44"
          >
            {readyDatasets.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
          <Button variant="ghost" size="sm" onClick={() => setRunKey((key) => key + 1)} disabled={!canRun || running}>
            <RefreshCw className={cn("size-3.5", running && "animate-spin")} aria-hidden /> Refresh
          </Button>
          <Button variant="outline" size="sm" onClick={() => void openSave()} disabled={!preview}>
            <LayoutGrid className="size-3.5" aria-hidden /> Add to dashboard
          </Button>
        </div>
      </header>

      {notice ? (
        <div className="mt-3 flex items-center justify-between rounded-control border border-success/25 bg-success-muted px-3 py-2 text-xs text-success">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="size-3.5" aria-hidden /> {notice}
          </span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss message">
            <X className="size-3.5" aria-hidden />
          </button>
        </div>
      ) : null}

      <div className="mt-4 grid gap-4 xl:grid-cols-[250px_minmax(0,1fr)_340px]">
        <aside className="min-w-0 rounded-panel border border-border bg-surface">
          <div className="border-b border-border p-3">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold">Data fields</h2>
              <span className="text-[10px] text-subtle-foreground">{columns.length} columns</span>
            </div>
            <SearchInput
              className="mt-2"
              value={fieldQuery}
              onChange={(event) => setFieldQuery(event.target.value)}
              placeholder="Search fields…"
              aria-label="Search data fields"
            />
          </div>
          <div className="max-h-[calc(100dvh-16rem)] overflow-y-auto p-2">
            {profileLoading ? (
              <LoadingState rows={5} label="Loading fields" />
            ) : (
              <>
                <p className="px-2 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-subtle-foreground">
                  Dimensions · {filteredDimensions.length}
                </p>
                {filteredDimensions.length === 0 ? (
                  <p className="px-2 py-1.5 text-[11px] text-subtle-foreground">No matching dimensions.</p>
                ) : (
                  filteredDimensions.map((column) => (
                    <FieldButton
                      key={column.name}
                      column={column}
                      kind="dimension"
                      active={groupBy === column.name}
                      onSelect={() => {
                        setGroupBy(column.name);
                        if (chartType === "kpi") setChartType("bar");
                      }}
                    />
                  ))
                )}
                <p className="mt-3 px-2 pb-1 text-[10px] font-semibold uppercase tracking-[0.12em] text-subtle-foreground">
                  Measures · {filteredMeasures.length}
                </p>
                {filteredMeasures.length === 0 ? (
                  <p className="px-2 py-1.5 text-[11px] text-subtle-foreground">No numeric measures detected.</p>
                ) : (
                  filteredMeasures.map((column) => (
                    <FieldButton
                      key={column.name}
                      column={column}
                      kind="measure"
                      active={metric === column.name}
                      onSelect={() => setMetric(column.name)}
                    />
                  ))
                )}
                <div className="mt-3 border-t border-border pt-2">
                  <button
                    type="button"
                    onClick={() => {
                      setMetric("*");
                      setAggregation("count");
                    }}
                    className={cn(
                      "flex w-full items-center gap-2 rounded-control px-2 py-1.5 text-left text-[11px] hover:bg-surface-muted",
                      metric === "*" && "bg-accent-muted text-accent-muted-foreground",
                    )}
                  >
                    <span className="font-mono text-[9px] font-semibold uppercase text-subtle-foreground">Σ</span>
                    <span className="flex-1">Row count</span>
                  </button>
                </div>
              </>
            )}
          </div>
        </aside>

        <main className="min-w-0 space-y-3">
          <Card className="overflow-hidden">
            <div className="flex flex-wrap items-start justify-between gap-2 border-b border-border px-4 py-3">
              <div className="min-w-0">
                <h2 className="truncate text-sm font-semibold">{resolvedTitle}</h2>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  {chartType === "table"
                    ? "Verified rows from this dataset"
                    : `${CHART_OPTIONS.find((option) => option.value === chartType)?.label ?? "Chart"} · ${aggregation.replaceAll("_", " ")}${groupBy ? ` by ${groupBy.replaceAll("_", " ")}` : ""}`}
                </p>
              </div>
              <div className="flex items-center gap-1">
                {preview?.analysis.sql?.validated ? (
                  <span className="flex items-center gap-1 rounded-full bg-success-muted px-2 py-0.5 text-[10px] text-success">
                    <CheckCircle2 className="size-3" aria-hidden /> Verified
                  </span>
                ) : null}
                <Tooltip label="Duplicate view">
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Duplicate exploration"
                    onClick={() => {
                      setTitle(`${resolvedTitle} copy`);
                      setRunKey((key) => key + 1);
                    }}
                  >
                    <Copy className="size-3.5" aria-hidden />
                  </Button>
                </Tooltip>
                <Tooltip label="Download verified result as CSV">
                  <Button variant="ghost" size="icon" aria-label="Download result CSV" onClick={exportCsv} disabled={!preview?.analysis.result}>
                    <Download className="size-3.5" aria-hidden />
                  </Button>
                </Tooltip>
                <Tooltip label="Save to a dashboard">
                  <Button variant="ghost" size="icon" aria-label="Save exploration" onClick={() => void openSave()} disabled={!preview}>
                    <Save className="size-3.5" aria-hidden />
                  </Button>
                </Tooltip>
              </div>
            </div>
            <div className="min-h-[330px] p-4">
              {running && !preview ? (
                <div className="flex h-[330px] items-center justify-center gap-2 text-xs text-muted-foreground" role="status">
                  <Loader2 className="size-4 animate-spin" aria-hidden /> Validating and executing the exploration…
                </div>
              ) : queryError ? (
                <ErrorState
                  title="Exploration blocked"
                  description={queryError}
                  onRetry={() => setRunKey((key) => key + 1)}
                />
              ) : preview?.analysis.result ? (
                <div className={cn("h-[330px]", chartType === "table" && "h-auto")}>
                  <ChartContainer minHeight={chartType === "table" ? 0 : 330} title={undefined} description={undefined}>
                    <VisualizationRenderer
                      type={vizForChart(chartType, preview.analysis.visualization?.primary.type)}
                      result={preview.analysis.result}
                      datasetName={dataset?.name}
                    />
                  </ChartContainer>
                </div>
              ) : (
                <EmptyState
                  compact
                  icon={<BarChart3 aria-hidden />}
                  title="Choose fields to build a view"
                  description="Pick a measure, then group it by a dimension or date. Souly will validate the query before running it."
                />
              )}
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-4 py-2 text-[10px] text-subtle-foreground">
              <span>
                {preview?.analysis.result
                  ? `${formatCompact(preview.analysis.result.row_count)} result rows · read-only query`
                  : "No query executed yet"}
              </span>
              {preview?.analysis.sql ? (
                <button
                  type="button"
                  onClick={() => setShowSql((value) => !value)}
                  className="flex items-center gap-1 hover:text-foreground"
                >
                  <Code2 className="size-3" aria-hidden />
                  {showSql ? "Hide SQL" : "View evidence"}
                  <ChevronDown className={cn("size-3 transition-transform", showSql && "rotate-180")} aria-hidden />
                </button>
              ) : null}
            </div>
          </Card>

          {showSql && preview?.analysis.sql ? (
            <SQLPanel
              sql={executedSql(preview.analysis.sql) ?? preview.analysis.sql.query}
              title="Validated SQL executed for this view"
            />
          ) : null}

          {preview?.analysis.insights ? (
            <Card className="p-4">
              <InsightList insights={flattenInsights(preview.analysis.insights).slice(0, 3)} title="What the result shows" />
            </Card>
          ) : null}
        </main>

        <aside className="min-w-0 space-y-3">
          <Card className="overflow-hidden">
            <div className="border-b border-border px-3 py-2.5">
              <h2 className="text-xs font-semibold">Configure</h2>
            </div>
            <div className="space-y-3 p-3">
              <div className="space-y-1">
                <span className="text-[10px] font-medium uppercase tracking-[0.08em] text-subtle-foreground">Visualization</span>
                <div className="grid grid-cols-4 gap-1">
                  {CHART_OPTIONS.map((option) => {
                    const Icon = option.icon;
                    return (
                      <Tooltip key={option.value} label={option.label}>
                        <button
                          type="button"
                          onClick={() => setChartType(option.value)}
                          aria-label={option.label}
                          aria-pressed={chartType === option.value}
                          className={cn(
                            "flex h-8 items-center justify-center rounded-control border border-border text-muted-foreground hover:bg-surface-muted hover:text-foreground",
                            chartType === option.value && "border-accent/30 bg-accent-muted text-accent-muted-foreground",
                          )}
                        >
                          <Icon className="size-3.5" aria-hidden />
                        </button>
                      </Tooltip>
                    );
                  })}
                </div>
              </div>

              <label className="block space-y-1">
                <span className="text-[10px] font-medium uppercase tracking-[0.08em] text-subtle-foreground">Chart title</span>
                <Input value={title} onChange={(event) => setTitle(event.target.value)} placeholder={resolvedTitle} className="h-8 text-xs" />
              </label>

              <label className="block space-y-1">
                <span className="text-[10px] font-medium uppercase tracking-[0.08em] text-subtle-foreground">Measure</span>
                <Select
                  value={metric}
                  onChange={(event) => {
                    setMetric(event.target.value);
                    if (event.target.value === "*") setAggregation("count");
                  }}
                  wrapperClassName="w-full"
                >
                  {measures.map((column) => (
                    <option key={column.name} value={column.name}>{column.name}</option>
                  ))}
                  <option value="*">Row count</option>
                </Select>
              </label>

              <label className="block space-y-1">
                <span className="text-[10px] font-medium uppercase tracking-[0.08em] text-subtle-foreground">Aggregation</span>
                <Select
                  value={metric === "*" ? "count" : aggregation}
                  onChange={(event) => setAggregation(event.target.value as DashboardWidgetSpec["aggregation"])}
                  disabled={metric === "*"}
                  wrapperClassName="w-full"
                >
                  {AGGREGATIONS.map((option) => (
                    <option key={option.value} value={option.value}>{option.label}</option>
                  ))}
                </Select>
              </label>

              {chartType !== "kpi" ? (
                <label className="block space-y-1">
                  <span className="text-[10px] font-medium uppercase tracking-[0.08em] text-subtle-foreground">Group by</span>
                  <Select value={groupBy} onChange={(event) => setGroupBy(event.target.value)} wrapperClassName="w-full">
                    <option value="">No grouping</option>
                    {columns.map((column) => (
                      <option key={column.name} value={column.name}>{column.name}</option>
                    ))}
                  </Select>
                </label>
              ) : null}

              {chartType !== "kpi" && chartType !== "table" ? (
                <div className="grid grid-cols-2 gap-2">
                  <label className="block space-y-1">
                    <span className="text-[10px] font-medium uppercase tracking-[0.08em] text-subtle-foreground">Sort</span>
                    <Select value={sort} onChange={(event) => setSort(event.target.value as "asc" | "desc")} wrapperClassName="w-full">
                      <option value="desc">High to low</option>
                      <option value="asc">Low to high</option>
                    </Select>
                  </label>
                  <label className="block space-y-1">
                    <span className="text-[10px] font-medium uppercase tracking-[0.08em] text-subtle-foreground">Limit</span>
                    <Input
                      type="number"
                      min={1}
                      max={200}
                      value={limit}
                      onChange={(event) => setLimit(Math.min(200, Math.max(1, Number(event.target.value) || 1)))}
                      className="h-8 text-xs tabular-nums"
                    />
                  </label>
                </div>
              ) : null}

              <div className="space-y-2 border-t border-border pt-3">
                <div className="flex items-center gap-1.5">
                  <Filter className="size-3 text-subtle-foreground" aria-hidden />
                  <span className="text-[10px] font-medium uppercase tracking-[0.08em] text-subtle-foreground">Filters</span>
                  {filters.length > 0 ? (
                    <span className="rounded-full bg-accent-muted px-1.5 text-[9px] text-accent-muted-foreground">{filters.length}</span>
                  ) : null}
                </div>
                {filters.map((filter) => (
                  <div key={`${filter.column}-${filter.operator}`} className="flex items-center gap-1 rounded-control border border-border bg-surface-muted/50 px-2 py-1 text-[10px]">
                    <span className="min-w-0 flex-1 truncate">
                      {filter.column} {filter.operator.replaceAll("_", " ")}{" "}
                      {Array.isArray(filter.value) ? filter.value.join("–") : String(filter.value ?? "")}
                    </span>
                    <button
                      type="button"
                      aria-label={`Remove ${filter.column} filter`}
                      onClick={() => setFilters((current) => current.filter((item) => item !== filter))}
                      className="text-subtle-foreground hover:text-destructive"
                    >
                      <X className="size-3" aria-hidden />
                    </button>
                  </div>
                ))}
                <div className="grid grid-cols-[1fr_auto] gap-1">
                  <Select value={filterColumn} onChange={(event) => setFilterColumn(event.target.value)} aria-label="Filter field" wrapperClassName="w-full">
                    {columns.map((column) => (
                      <option key={column.name} value={column.name}>{column.name}</option>
                    ))}
                  </Select>
                  <Select value={filterOperator} onChange={(event) => setFilterOperator(event.target.value as DashboardFilterOperator)} aria-label="Filter operator" wrapperClassName="w-24">
                    {FILTER_OPERATORS.map((operator) => (
                      <option key={operator.value} value={operator.value}>{operator.label}</option>
                    ))}
                  </Select>
                </div>
                {filterOperator !== "is_null" && filterOperator !== "not_null" ? (
                  <div className="flex gap-1">
                    <Input
                      value={filterValue}
                      onChange={(event) => {
                        setFilterValue(event.target.value);
                        setFilterError(null);
                      }}
                      placeholder="Value"
                      className="h-8 text-xs"
                      aria-label="Filter value"
                      aria-invalid={filterError ? true : undefined}
                      aria-describedby={filterError ? "explore-filter-error" : undefined}
                    />
                    <Button type="button" variant="outline" size="sm" onClick={addFilter} aria-label="Add filter">
                      <Plus className="size-3.5" aria-hidden />
                    </Button>
                  </div>
                ) : null}
                {filterError ? (
                  <p id="explore-filter-error" role="alert" className="text-[11px] text-destructive">
                    {filterError}
                  </p>
                ) : null}
                {filterOperator === "is_null" || filterOperator === "not_null" ? (
                  <Button type="button" variant="outline" size="sm" className="w-full" onClick={addFilter}>
                    Add filter
                  </Button>
                ) : null}
              </div>
            </div>
          </Card>

          <Card className="overflow-hidden border-accent/20">
            <div className="flex items-center gap-2 border-b border-border px-3 py-2.5">
              <Sparkles className="size-3.5 text-accent" aria-hidden />
              <h2 className="text-xs font-semibold">Ask Souly</h2>
              <span className="ml-auto rounded-full bg-accent-muted px-1.5 py-0.5 text-[9px] text-accent-muted-foreground">Advisory</span>
            </div>
            <div className="space-y-2 p-3">
              <p className="text-[11px] leading-5 text-muted-foreground">
                Ask a business question. Souly uses the verified analysis pipeline and returns its SQL and evidence.
              </p>
              <div className="flex flex-wrap gap-1">
                {suggestions.slice(0, 2).map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    onClick={() => void askSouly(suggestion)}
                    disabled={asking}
                    className="rounded-full border border-border px-2 py-0.5 text-left text-[10px] text-muted-foreground hover:bg-surface-muted hover:text-foreground"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
              <div className="flex items-end gap-1">
                <textarea
                  value={question}
                  onChange={(event) => setQuestion(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      void askSouly();
                    }
                  }}
                  rows={2}
                  placeholder="Why did revenue change last month?"
                  aria-label="Ask Souly about this dataset"
                  className="min-h-14 flex-1 resize-none rounded-control border border-border bg-surface px-2.5 py-2 text-xs outline-none focus:border-border-strong"
                />
                <Button size="icon" aria-label="Ask Souly" disabled={asking || !question.trim()} onClick={() => void askSouly()}>
                  {asking ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <ArrowRight className="size-3.5" aria-hidden />}
                </Button>
              </div>
              {aiError ? <p role="alert" className="text-[11px] leading-4 text-destructive">{aiError}</p> : null}
              {aiAnalysis ? (
                <div className="space-y-2 rounded-control border border-border bg-surface-muted/40 p-2.5">
                  <p className="text-xs leading-5 text-foreground">{aiAnalysis.summary ?? "The analysis completed without a narrative summary."}</p>
                  {aiAnalysis.insights ? (
                    <InsightList insights={flattenInsights(aiAnalysis.insights).slice(0, 2)} title="Evidence" />
                  ) : null}
                  {aiAnalysis.result && aiAnalysis.visualization ? (
                    <div className="h-40">
                      <VisualizationRenderer type={aiAnalysis.visualization.primary.type} result={aiAnalysis.result} />
                    </div>
                  ) : null}
                  <div className="flex items-center justify-between gap-2">
                    <Link href={`/analysis/${aiAnalysis.analysis_id}`} className="text-[10px] font-medium text-accent hover:underline">
                      Open full analysis & evidence
                    </Link>
                    {aiAnalysis.sql ? (
                      <span className={cn("text-[10px]", aiAnalysis.sql.validated ? "text-success" : "text-destructive")}>
                        {aiAnalysis.sql.validated ? "SQL validated" : "SQL not executed"}
                      </span>
                    ) : null}
                  </div>
                </div>
              ) : null}
            </div>
          </Card>
        </aside>
      </div>

      <Modal
        open={saveOpen}
        onClose={() => setSaveOpen(false)}
        title="Save to a dashboard"
        description="The widget is rebuilt and verified by the backend. No browser SQL is stored."
        footer={
          <>
            <Button variant="ghost" size="sm" onClick={() => setSaveOpen(false)} disabled={saving}>Cancel</Button>
            <Button size="sm" onClick={() => void saveToDashboard()} disabled={saving}>
              {saving ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <LayoutGrid className="size-3.5" aria-hidden />}
              Save widget
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <label className="block space-y-1">
            <span className="text-xs font-medium">Widget title</span>
            <Input value={saveName} onChange={(event) => setSaveName(event.target.value)} />
          </label>
          <label className="block space-y-1">
            <span className="text-xs font-medium">Dashboard</span>
            {boards === null ? (
              <p className="text-xs text-muted-foreground">Loading dashboards…</p>
            ) : (
              <Select value={saveTarget} onChange={(event) => setSaveTarget(event.target.value)}>
                <option value="__new__">New dashboard for {dataset?.name}</option>
                {boards.map((board) => (
                  <option key={board.id} value={board.id}>{board.name}</option>
                ))}
              </Select>
            )}
          </label>
          {saveError ? <p role="alert" className="text-xs text-destructive">{saveError}</p> : null}
          <p className="rounded-control border border-border bg-surface-muted/50 px-2.5 py-2 text-[11px] leading-4 text-muted-foreground">
            The final schema, SQL validation and row limits remain authoritative. This action persists a dashboard widget and its verified analysis.
          </p>
        </div>
      </Modal>
    </div>
  );
}
