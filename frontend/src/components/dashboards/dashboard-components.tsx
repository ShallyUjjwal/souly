"use client";

import * as React from "react";
import Link from "next/link";
import {
  BarChart3,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Copy,
  GripVertical,
  LayoutGrid,
  Loader2,
  Minus,
  Pencil,
  Plus,
  Sparkles,
  Table2,
  Trash2,
} from "lucide-react";
import type {
  DashboardItemDetail,
  DashboardItemType,
  DashboardSummary,
  DashboardWidgetSpec,
  DashboardWidgetType,
} from "@/lib/types";
import { api } from "@/lib/api";
import { formatCompact } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { VisualizationRenderer, derivedVisualizationType } from "@/components/charts/renderer";
import { ChartContainer } from "@/components/charts/chart-container";
import { InsightList, flattenInsights } from "@/components/insights/insight-components";
import { DataTable } from "@/components/ui/data-table";

// ------------------------------------------------------------- library card

export function DashboardCard({ dashboard }: { dashboard: DashboardSummary }) {
  return (
    <Card className="group transition-shadow hover:shadow-md">
      <Link
        href={`/dashboard/${dashboard.id}`}
        className="flex h-full flex-col p-5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring rounded-xl"
      >
        <div className="flex items-start justify-between gap-3">
          <h3 className="truncate text-sm font-semibold tracking-tight group-hover:text-accent">
            {dashboard.name}
          </h3>
          <span className="flex shrink-0 items-center gap-1 text-xs text-muted-foreground tabular-nums">
            <LayoutGrid className="size-3" aria-hidden />
            {dashboard.item_count}
          </span>
        </div>
        {dashboard.description ? (
          <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-muted-foreground">
            {dashboard.description}
          </p>
        ) : null}
        <p className="mt-auto pt-3 text-xs text-subtle-foreground">Updated just now</p>
      </Link>
    </Card>
  );
}

// --------------------------------------------------------------- board item

const ITEM_TYPE_LABELS: Record<DashboardItemType, string> = {
  kpi: "KPI",
  chart: "Chart",
  table: "Table",
  insight: "Insight",
};

/** A verified-analysis indicator: SQL validated + executed + result returned. */
function VerifiedBadge({ item }: { item: DashboardItemDetail }) {
  const executed = item.analysis.result !== null;
  return (
    <span
      className="flex items-center gap-1 text-[11px] text-subtle-foreground"
      title="Built from a verified analysis: SQL validated and executed against the dataset."
    >
      <CheckCircle2 className={cn("size-3", executed ? "text-success" : "text-subtle-foreground")} aria-hidden />
      Verified analysis
    </span>
  );
}

function widgetSpec(item: DashboardItemDetail): DashboardWidgetSpec | undefined {
  const widget = item.configuration?.widget;
  return widget && typeof widget === "object" ? widget : undefined;
}

const WIDGET_CHART_TYPES: Partial<Record<DashboardWidgetType, "line" | "bar" | "pie" | "donut" | "area">> = {
  line: "line",
  bar: "bar",
  pie: "pie",
  donut: "donut",
  area: "area",
};

function ItemBody({ item }: { item: DashboardItemDetail }) {
  const brief = item.analysis;
  const result = brief.result;
  const spec = widgetSpec(item);
  const widgetType = spec?.widget_type;
  const isKpi = widgetType === "kpi" || (!widgetType && item.item_type === "kpi");
  const isTable = widgetType === "table" || (!widgetType && item.item_type === "table");

  if (item.item_type === "insight") {
    const insights = flattenInsights(brief.insights);
    if (insights.length === 0) {
      return <p className="text-sm text-muted-foreground">No insights were generated for this analysis.</p>;
    }
    return <InsightList insights={insights.slice(0, 3)} title={undefined} />;
  }

  if (!result) {
    return (
      <p className="text-sm text-muted-foreground">
        This analysis produced no executable result, so there is nothing to show on the board.
      </p>
    );
  }

  if (isKpi) {
    // Presentation-only: read the value from the verified result; never recompute.
    const numeric = result.columns.find((c) => c.type === "numeric" || c.type === "integer");
    const raw = numeric ? result.rows[0]?.[numeric.name] : null;
    const display =
      raw === null || raw === undefined
        ? "—"
        : typeof raw === "number"
          ? formatCompact(raw)
          : raw;
    return (
      <div className="flex h-full flex-col justify-center">
        <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
          {numeric?.name ?? "Value"}
        </span>
        <span className="mt-1 truncate text-3xl font-semibold tracking-tight tabular-nums">{display}</span>
        <p className="mt-1 truncate text-xs text-muted-foreground">{brief.question}</p>
      </div>
    );
  }

  if (isTable) {
    return (
      <div className="h-full overflow-auto">
        <DataTable
          columns={result.columns}
          rows={result.rows}
          truncated={result.truncated}
          caption={
            result.truncated
              ? "Showing a limited result set"
              : `${formatCompact(result.row_count)} rows`
          }
        />
      </div>
    );
  }

  // The saved widget specification owns the chart type. The backend's
  // recommendation is only used for legacy, spec-less cards.
  const vizType =
    (widgetType === "bar" && spec?.chart_configuration?.orientation === "horizontal"
      ? "horizontal_bar"
      : widgetType
        ? WIDGET_CHART_TYPES[widgetType]
        : undefined) ??
    brief.visualization?.primary.type ??
    derivedVisualizationType(result);
  return (
    <ChartContainer
      title={undefined}
      description={undefined}
      source={undefined}
      minHeight={160}
    >
      <VisualizationRenderer type={vizType} result={result} />
    </ChartContainer>
  );
}

export interface BoardItemProps {
  item: DashboardItemDetail;
  editMode: boolean;
  onMove?: (item: DashboardItemDetail, dx: number, dy: number) => void;
  onResize?: (item: DashboardItemDetail, dw: number, dh: number) => void;
  onRemove?: (item: DashboardItemDetail) => void;
  onEdit?: (item: DashboardItemDetail) => void;
  onDuplicate?: (item: DashboardItemDetail) => void;
  onDragStart?: (event: React.DragEvent<HTMLDivElement>, item: DashboardItemDetail) => void;
  onDrop?: (event: React.DragEvent<HTMLDivElement>, item: DashboardItemDetail) => void;
  onDragEnd?: () => void;
  dragging?: boolean;
}

export function BoardItem({
  item,
  editMode,
  onMove,
  onResize,
  onRemove,
  onEdit,
  onDuplicate,
  onDragStart,
  onDrop,
  onDragEnd,
  dragging,
}: BoardItemProps) {
  const spec = widgetSpec(item);
  const style = {
    "--grid-x": item.position_x,
    "--grid-y": item.position_y,
    "--grid-w": item.width,
    "--grid-h": item.height,
  } as React.CSSProperties;

  return (
    <div
      style={style}
      className={cn("dashboard-item min-w-0", dragging && "opacity-50")}
      draggable={editMode && Boolean(onDragStart)}
      onDragStart={(event) => onDragStart?.(event, item)}
      onDragOver={(event) => {
        if (onDrop) event.preventDefault();
      }}
      onDrop={(event) => onDrop?.(event, item)}
      onDragEnd={onDragEnd}
      data-widget-id={item.id}
    >
      <Card className="flex h-full flex-col overflow-hidden">
        <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-2.5">
          <div className="flex min-w-0 items-start gap-1.5">
            {editMode ? (
              <GripVertical
                className="mt-0.5 size-3.5 shrink-0 cursor-grab text-subtle-foreground"
                aria-hidden
              />
            ) : null}
            <div className="min-w-0">
              <p className="truncate text-sm font-medium">{item.title ?? item.analysis.question}</p>
              <VerifiedBadge item={item} />
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-0.5">
            {editMode ? (
              <>
                <button
                  type="button"
                  aria-label="Move item left"
                  disabled={item.position_x === 0}
                  onClick={() => onMove?.(item, -1, 0)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground disabled:opacity-40"
                >
                  <ChevronLeft className="size-3.5" aria-hidden />
                </button>
                <button
                  type="button"
                  aria-label="Move item right"
                  disabled={item.position_x + item.width >= 12}
                  onClick={() => onMove?.(item, 1, 0)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground disabled:opacity-40"
                >
                  <ChevronRight className="size-3.5" aria-hidden />
                </button>
                <button
                  type="button"
                  aria-label="Move item up"
                  disabled={item.position_y === 0}
                  onClick={() => onMove?.(item, 0, -1)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground disabled:opacity-40"
                >
                  <ChevronUp className="size-3.5" aria-hidden />
                </button>
                <button
                  type="button"
                  aria-label="Move item down"
                  onClick={() => onMove?.(item, 0, 1)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground disabled:opacity-40"
                >
                  <ChevronDown className="size-3.5" aria-hidden />
                </button>
                <button
                  type="button"
                  aria-label="Shrink item"
                  onClick={() => onResize?.(item, -1, 0)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground"
                >
                  <Minus className="size-3.5" aria-hidden />
                </button>
                <button
                  type="button"
                  aria-label="Grow item"
                  onClick={() => onResize?.(item, 1, 0)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground"
                >
                  <Plus className="size-3.5" aria-hidden />
                </button>
                <button
                  type="button"
                  aria-label="Edit widget"
                  onClick={() => onEdit?.(item)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground"
                >
                  <Pencil className="size-3.5" aria-hidden />
                </button>
                <button
                  type="button"
                  aria-label="Duplicate widget"
                  onClick={() => onDuplicate?.(item)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground"
                >
                  <Copy className="size-3.5" aria-hidden />
                </button>
                <button
                  type="button"
                  aria-label="Remove from board"
                  onClick={() => onRemove?.(item)}
                  className="rounded p-1 text-destructive hover:bg-destructive-muted"
                >
                  <Trash2 className="size-3.5" aria-hidden />
                </button>
              </>
            ) : (
              <Link
                href={`/analysis/${item.analysis_id}`}
                className="text-xs text-muted-foreground underline-offset-2 hover:text-foreground hover:underline"
              >
                Open analysis
              </Link>
            )}
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-auto p-4">
          <ItemBody item={item} />
        </div>
        <p className="flex items-center justify-between gap-2 border-t border-border px-4 py-1.5 text-[11px] text-subtle-foreground">
          <span>{spec ? `${spec.aggregation} of ${spec.metric.replaceAll("_", " ")}` : ITEM_TYPE_LABELS[item.item_type]}</span>
          {spec?.dimension || spec?.time_column ? (
            <span className="truncate">by {spec.dimension ?? spec.time_column}</span>
          ) : null}
        </p>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------- the grid

export function DashboardGrid({
  items,
  editMode,
  onMove,
  onResize,
  onRemove,
  onEdit,
  onDuplicate,
  onDragStart,
  onDrop,
  onDragEnd,
  draggingId,
}: {
  items: DashboardItemDetail[];
  editMode: boolean;
  onMove?: BoardItemProps["onMove"];
  onResize?: BoardItemProps["onResize"];
  onRemove?: BoardItemProps["onRemove"];
  onEdit?: BoardItemProps["onEdit"];
  onDuplicate?: BoardItemProps["onDuplicate"];
  onDragStart?: BoardItemProps["onDragStart"];
  onDrop?: BoardItemProps["onDrop"];
  onDragEnd?: BoardItemProps["onDragEnd"];
  draggingId?: string | null;
}) {
  return (
    <div
      className={cn(
        "dashboard-grid",
        editMode && "rounded-xl border border-dashed border-border bg-surface-muted/20 p-2",
      )}
      aria-label="Dashboard board"
    >
      {items.map((item) => (
        <BoardItem
          key={item.id}
          item={item}
          editMode={editMode}
          onMove={onMove}
          onResize={onResize}
          onRemove={onRemove}
          onEdit={onEdit}
          onDuplicate={onDuplicate}
          onDragStart={onDragStart}
          onDrop={onDrop}
          onDragEnd={onDragEnd}
          dragging={draggingId === item.id}
        />
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- empty state

export function DashboardEmptyState({
  onGenerate,
  onAddWidget,
  onTemplate,
}: {
  onGenerate?: () => void;
  onAddWidget?: () => void;
  onTemplate?: () => void;
} = {}) {
  return (
    <div className="rounded-2xl border border-dashed border-border bg-surface-muted/40 px-6 py-14 text-center">
      <div className="mx-auto flex size-11 items-center justify-center rounded-xl border border-border bg-surface shadow-xs">
        <BarChart3 className="size-5 text-accent" aria-hidden />
      </div>
      <h2 className="mt-4 text-base font-semibold tracking-tight">This board is empty</h2>
      <p className="mx-auto mt-1.5 max-w-md text-sm leading-6 text-muted-foreground">
        Generate a dashboard with AI, add a widget manually, or start from a template.
        You can still Add verified analyses from the Analyst workspace at any time.
      </p>
      <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
        {onGenerate ? (
          <Button size="sm" onClick={onGenerate}>
            <Sparkles className="size-3.5" aria-hidden /> Generate with AI
          </Button>
        ) : null}
        {onAddWidget ? (
          <Button variant="outline" size="sm" onClick={onAddWidget}>
            <Plus className="size-3.5" aria-hidden /> Add widget
          </Button>
        ) : null}
        {onTemplate ? (
          <Button variant="outline" size="sm" onClick={onTemplate}>
            <LayoutGrid className="size-3.5" aria-hidden /> Use a template
          </Button>
        ) : null}
      </div>
      {!onGenerate && !onAddWidget && !onTemplate ? (
        <Link href="/" className="mt-4 inline-block">
          <Button variant="outline" size="sm">
            <Table2 className="size-3.5" aria-hidden /> Explore Analyses
          </Button>
        </Link>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------- add-to-board flow

export function AddToBoardDialog({
  datasetId,
  analysisId,
  onAdded,
  onClose,
}: {
  datasetId: string;
  analysisId: string;
  onAdded: (dashboardName: string) => void;
  onClose: () => void;
}) {
  const [boards, setBoards] = React.useState<DashboardSummary[] | null>(null);
  const [selected, setSelected] = React.useState<string>("");
  const [creating, setCreating] = React.useState(false);
  const [newName, setNewName] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    api
      .listDashboards(datasetId)
      .then((list) => {
        if (!alive) return;
        setBoards(list);
        setSelected(list[0]?.id ?? "");
      })
      .catch(() => alive && setBoards([]));
    return () => {
      alive = false;
    };
  }, [datasetId]);

  async function handleAdd() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      let boardId = selected;
      let boardName = boards?.find((b) => b.id === selected)?.name ?? "";
      if (creating) {
        const created = await api.createDashboard({
          dataset_id: datasetId,
          name: newName.trim() || "Untitled board",
        });
        boardId = created.id;
        boardName = created.name;
      }
      await api.addDashboardItem(boardId, {
        analysis_id: analysisId,
        item_type: "chart",
        width: 6,
        height: 4,
      });
      onAdded(boardName);
    } catch (e) {
      setError(e instanceof Error ? e.message : "The analysis couldn't be added.");
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Add to board">
      <div className="absolute inset-0 bg-foreground/20" onClick={onClose} />
      <div className="absolute left-1/2 top-1/2 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-surface p-5 shadow-xl">
        <h2 className="text-sm font-semibold tracking-tight">Add to Board</h2>
        {boards === null ? (
          <p className="mt-4 text-sm text-muted-foreground">Loading boards…</p>
        ) : creating ? (
          <div className="mt-4">
            <label htmlFor="new-board-name" className="text-xs text-muted-foreground">
              New board name
            </label>
            <input
              id="new-board-name"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="e.g. Revenue Overview"
              className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm outline-none focus:border-border-strong"
            />
          </div>
        ) : boards.length === 0 ? (
          <p className="mt-3 text-sm text-muted-foreground">
            No boards for this dataset yet — create one below.
          </p>
        ) : (
          <ul className="mt-3 max-h-48 space-y-1 overflow-auto">
            {boards.map((b) => (
              <li key={b.id}>
                <button
                  type="button"
                  onClick={() => setSelected(b.id)}
                  className={cn(
                    "w-full rounded-lg border px-3 py-2 text-left text-sm transition-colors",
                    selected === b.id
                      ? "border-border-strong bg-surface-muted"
                      : "border-border hover:bg-surface-muted/60",
                  )}
                >
                  {b.name}
                  <span className="ml-2 text-xs text-muted-foreground">{b.item_count} items</span>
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
            <Plus className="size-3.5" aria-hidden /> Create New Board
          </button>
        ) : (
          <button
            type="button"
            onClick={() => setCreating(false)}
            className="mt-3 text-sm text-muted-foreground hover:text-foreground"
          >
            Use an existing board
          </button>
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
            disabled={busy || (creating ? newName.trim().length === 0 : !selected)}
          >
            {busy ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
            Add
          </Button>
        </div>
      </div>
    </div>
  );
}
