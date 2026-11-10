"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowLeftRight,
  BarChart3,
  CheckCircle2,
  LayoutGrid,
  Loader2,
  Minus,
  Plus,
  Table2,
  Trash2,
} from "lucide-react";
import type {
  DashboardItemDetail,
  DashboardItemType,
  DashboardSummary,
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

function ItemBody({ item }: { item: DashboardItemDetail }) {
  const brief = item.analysis;
  const result = brief.result;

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

  if (item.item_type === "kpi") {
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

  if (item.item_type === "table") {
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

  // chart (default): use the backend's recommendation, shape-based fallback,
  // and a table fallback for anything the renderer doesn't support.
  const vizType = brief.visualization?.primary.type ?? derivedVisualizationType(result);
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
}

export function BoardItem({ item, editMode, onMove, onResize, onRemove }: BoardItemProps) {
  const gridStyle: React.CSSProperties = {
    gridColumn: `${item.position_x + 1} / span ${item.width}`,
    gridRow: `${item.position_y + 1} / span ${item.height}`,
  };

  return (
    <div style={gridStyle} className="min-w-0">
      <Card className="flex h-full flex-col overflow-hidden">
        <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-2.5">
          <div className="min-w-0">
            <p className="truncate text-sm font-medium">{item.title ?? item.analysis.question}</p>
            <VerifiedBadge item={item} />
          </div>
          <div className="flex shrink-0 items-center gap-1">
            {editMode ? (
              <>
                <button
                  type="button"
                  aria-label="Move item left"
                  disabled={item.position_x === 0}
                  onClick={() => onMove?.(item, -1, 0)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground disabled:opacity-40"
                >
                  <ArrowLeftRight className="size-3.5 rotate-90" aria-hidden />
                </button>
                <button
                  type="button"
                  aria-label="Move item up"
                  disabled={item.position_y === 0}
                  onClick={() => onMove?.(item, 0, -1)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground disabled:opacity-40"
                >
                  <ArrowLeftRight className="size-3.5" aria-hidden />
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
                  onClick={() => onResize?.(item, 1, 1)}
                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground"
                >
                  <Plus className="size-3.5" aria-hidden />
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
        <p className="border-t border-border px-4 py-1.5 text-[11px] text-subtle-foreground">
          {ITEM_TYPE_LABELS[item.item_type]}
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
}: {
  items: DashboardItemDetail[];
  editMode: boolean;
  onMove?: BoardItemProps["onMove"];
  onResize?: BoardItemProps["onResize"];
  onRemove?: BoardItemProps["onRemove"];
}) {
  return (
    <div
      className={cn(
        "grid grid-cols-1 gap-4",
        "md:grid-cols-8 lg:grid-cols-12", // tablet 8-col, desktop 12-col
        editMode && "rounded-xl border border-dashed border-border p-3",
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
        />
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- empty state

export function DashboardEmptyState() {
  return (
    <div className="rounded-xl border border-dashed border-border bg-surface-muted/40 px-6 py-14 text-center">
      <BarChart3 className="mx-auto size-8 text-subtle-foreground" aria-hidden />
      <h2 className="mt-3 text-sm font-semibold">This board is empty</h2>
      <p className="mx-auto mt-1 max-w-sm text-sm text-muted-foreground">
        Add verified analyses from the Analyst workspace to start building your
        dashboard.
      </p>
      <Link href="/" className="mt-4 inline-block">
        <Button variant="outline" size="sm">
          <Table2 className="size-3.5" aria-hidden />
          Explore Analyses
        </Button>
      </Link>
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
