"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowLeft,
  Check,
  Database,
  Download,
  Filter,
  LayoutGrid,
  Loader2,
  PanelRightClose,
  PanelRightOpen,
  Pencil,
  Plus,
  RefreshCw,
  Send,
  Settings,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type {
  DashboardDetail,
  DashboardEditProposal,
  DashboardFilter,
  DashboardFilterOperator,
  DashboardItemDetail,
  DashboardTemplateSummary,
  DashboardWidgetSpec,
  Dataset,
  DatasetProfileData,
} from "@/lib/types";
import { DashboardEmptyState, DashboardGrid } from "@/components/dashboards/dashboard-components";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/overlays";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

// ------------------------------------------------------------------ helpers

function friendly(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.friendlyMessage : fallback;
}

function specOf(item: DashboardItemDetail): DashboardWidgetSpec | undefined {
  const widget = item.configuration?.widget;
  return widget && typeof widget === "object" ? widget : undefined;
}

function nextPosition(items: DashboardItemDetail[]): { x: number; y: number; width: number; height: number } {
  if (items.length === 0) return { x: 0, y: 0, width: 6, height: 4 };
  return { x: 0, y: Math.max(...items.map((i) => i.position_y + i.height)), width: 6, height: 4 };
}

function defaultSize(type: DashboardWidgetSpec["widget_type"]): { width: number; height: number } {
  if (type === "kpi") return { width: 3, height: 2 };
  if (type === "table") return { width: 12, height: 5 };
  return { width: 6, height: 4 };
}

function filterLabel(filter: DashboardFilter): string {
  const value = Array.isArray(filter.value) ? filter.value.join(" – ") : filter.value;
  if (filter.operator === "is_null") return `${filter.column} is empty`;
  if (filter.operator === "not_null") return `${filter.column} is not empty`;
  return `${filter.column} ${filter.operator.replaceAll("_", " ")} ${value ?? ""}`.trim();
}

// --------------------------------------------------------------- page shell

/**
 * PATCH /dashboards/{id}/items/{item} returns layout fields only (no embedded
 * analysis). Replacing the card with that response dropped `analysis` and
 * broke rendering after a move/resize/drag; merge just the layout instead.
 */
function mergeLayout(current: DashboardItemDetail, updated: Partial<DashboardItemDetail>): DashboardItemDetail {
  return {
    ...current,
    title: updated.title ?? current.title,
    position_x: updated.position_x ?? current.position_x,
    position_y: updated.position_y ?? current.position_y,
    width: updated.width ?? current.width,
    height: updated.height ?? current.height,
    configuration: updated.configuration ?? current.configuration,
    updated_at: updated.updated_at ?? current.updated_at,
  };
}

export function DashboardStudio({ dashboardId }: { dashboardId: string }) {
  const router = useRouter();
  const [board, setBoard] = React.useState<DashboardDetail | null>(null);
  const [profile, setProfile] = React.useState<DatasetProfileData | null>(null);
  const [datasets, setDatasets] = React.useState<Dataset[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [notFound, setNotFound] = React.useState(false);
  const [loadError, setLoadError] = React.useState<string | null>(null);

  const [saving, setSaving] = React.useState(false);
  const [notice, setNotice] = React.useState("All changes saved");
  const [error, setError] = React.useState<string | null>(null);
  const [editMode, setEditMode] = React.useState(false);
  const [draggingId, setDraggingId] = React.useState<string | null>(null);
  const [dragId, setDragId] = React.useState<string | null>(null);

  const [settingsOpen, setSettingsOpen] = React.useState(false);
  const [metaName, setMetaName] = React.useState("");
  const [metaDescription, setMetaDescription] = React.useState("");
  const [deleteConfirm, setDeleteConfirm] = React.useState(false);

  const [widgetEditorOpen, setWidgetEditorOpen] = React.useState(false);
  const [editingItem, setEditingItem] = React.useState<DashboardItemDetail | null>(null);

  const [filterOpen, setFilterOpen] = React.useState(false);
  const [templatesOpen, setTemplatesOpen] = React.useState(false);
  const [templates, setTemplates] = React.useState<DashboardTemplateSummary[] | null>(null);
  const [templateBusy, setTemplateBusy] = React.useState<string | null>(null);
  const [exportOpen, setExportOpen] = React.useState(false);

  const [aiOpen, setAiOpen] = React.useState(true);
  const [aiInput, setAiInput] = React.useState("");
  const [aiBusy, setAiBusy] = React.useState(false);
  const [aiMessages, setAiMessages] = React.useState<AIMessage[]>([]);
  const [proposal, setProposal] = React.useState<DashboardEditProposal | null>(null);

  React.useEffect(() => {
    let alive = true;
    setLoading(true);
    setNotFound(false);
    setLoadError(null);
    api
      .getDashboard(dashboardId)
      .then(async (loaded) => {
        if (!alive) return;
        setBoard(loaded);
        setMetaName(loaded.name);
        setMetaDescription(loaded.description ?? "");
        setLoading(false);
        const [profileResult, datasetResult] = await Promise.allSettled([
          api.getDatasetProfile(loaded.dataset_id),
          api.listDatasets(),
        ]);
        if (!alive) return;
        if (profileResult.status === "fulfilled") setProfile(profileResult.value.profile);
        if (datasetResult.status === "fulfilled") setDatasets(datasetResult.value);
      })
      .catch((e) => {
        if (!alive) return;
        setLoading(false);
        if (e instanceof ApiError && e.status === 404) setNotFound(true);
        else setLoadError(friendly(e, "Something went wrong loading this dashboard."));
      });
    return () => {
      alive = false;
    };
  }, [dashboardId]);

  function replaceBoard(next: DashboardDetail) {
    setBoard(next);
    setMetaName(next.name);
    setMetaDescription(next.description ?? "");
  }

  async function refresh() {
    if (!board) return;
    setSaving(true);
    setNotice("Refreshing widgets…");
    setError(null);
    try {
      const next = await api.refreshDashboard(board.id);
      replaceBoard(next);
      setNotice("Widgets refreshed");
    } catch (e) {
      setError(friendly(e, "The dashboard couldn't be refreshed."));
      setNotice("Refresh failed");
    } finally {
      setSaving(false);
    }
  }

  async function patchItem(item: DashboardItemDetail, input: Record<string, unknown>) {
    if (!board) return;
    setSaving(true);
    setNotice("Saving layout…");
    setError(null);
    setBoard({
      ...board,
      items: board.items.map((i) => (i.id === item.id ? { ...i, ...(input as Partial<DashboardItemDetail>) } : i)),
    });
    try {
      const updated = await api.updateDashboardItem(board.id, item.id, input);
      setBoard((prev) =>
        prev ? { ...prev, items: prev.items.map((i) => (i.id === updated.id ? mergeLayout(i, updated) : i)) } : prev,
      );
      setNotice("All changes saved");
    } catch (e) {
      setBoard((prev) =>
        prev ? { ...prev, items: prev.items.map((i) => (i.id === item.id ? item : i)) } : prev,
      );
      setError(friendly(e, "The change couldn't be saved."));
      setNotice("Save failed");
    } finally {
      setSaving(false);
    }
  }

  async function move(item: DashboardItemDetail, dx: number, dy: number) {
    const maxX = Math.max(0, 12 - item.width);
    await patchItem(item, {
      position_x: Math.min(Math.max(0, item.position_x + dx), maxX),
      position_y: Math.max(0, item.position_y + dy),
    });
  }

  async function resize(item: DashboardItemDetail, dw: number, dh: number) {
    await patchItem(item, {
      width: Math.min(12, Math.max(2, item.width + dw)),
      height: Math.min(12, Math.max(1, item.height + dh)),
    });
  }

  async function duplicate(item: DashboardItemDetail) {
    if (!board) return;
    const spec = specOf(item);
    if (!spec) {
      setError("This legacy card has no editable widget specification to duplicate.");
      return;
    }
    setSaving(true);
    setNotice("Duplicating widget…");
    setError(null);
    try {
      const pos = nextPosition(board.items);
      const created = await api.createDashboardWidget(board.id, {
        widget: { ...spec, title: `${spec.title ?? item.title ?? "Widget"} copy` },
        position_x: pos.x,
        position_y: pos.y,
        width: item.width,
        height: item.height,
      });
      setBoard((prev) => (prev ? { ...prev, items: [...prev.items, created] } : prev));
      setEditMode(true);
      setNotice("Widget duplicated");
    } catch (e) {
      setError(friendly(e, "The widget couldn't be duplicated."));
      setNotice("Duplicate failed");
    } finally {
      setSaving(false);
    }
  }

  async function remove(item: DashboardItemDetail) {
    if (!board) return;
    const snapshot = board;
    setBoard({ ...board, items: board.items.filter((i) => i.id !== item.id) });
    setSaving(true);
    setNotice("Removing widget…");
    setError(null);
    try {
      await api.removeDashboardWidget(board.id, item.id);
      setNotice("All changes saved");
    } catch (e) {
      setBoard(snapshot);
      setError(friendly(e, "The widget couldn't be removed."));
      setNotice("Save failed");
    } finally {
      setSaving(false);
    }
  }

  function dragStart(event: React.DragEvent<HTMLDivElement>, item: DashboardItemDetail) {
    setDragId(item.id);
    setDraggingId(item.id);
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", item.id);
  }

  async function drop(event: React.DragEvent<HTMLDivElement>, target: DashboardItemDetail) {
    event.preventDefault();
    if (!board || !dragId || dragId === target.id) {
      setDragId(null);
      setDraggingId(null);
      return;
    }
    const source = board.items.find((i) => i.id === dragId);
    setDragId(null);
    setDraggingId(null);
    if (!source) return;
    const snapshot = board;
    const swapped = board.items.map((i) => {
      if (i.id === source.id) return { ...i, position_x: target.position_x, position_y: target.position_y };
      if (i.id === target.id) return { ...i, position_x: source.position_x, position_y: source.position_y };
      return i;
    });
    setBoard({ ...board, items: swapped });
    setSaving(true);
    setNotice("Saving layout…");
    setError(null);
    try {
      const [a, b] = await Promise.all([
        api.updateDashboardItem(board.id, source.id, {
          position_x: target.position_x,
          position_y: target.position_y,
        }),
        api.updateDashboardItem(board.id, target.id, {
          position_x: source.position_x,
          position_y: source.position_y,
        }),
      ]);
      setBoard((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((i) =>
                i.id === a.id ? mergeLayout(i, a) : i.id === b.id ? mergeLayout(i, b) : i,
              ),
            }
          : prev,
      );
      setNotice("All changes saved");
    } catch (e) {
      setBoard(snapshot);
      setError(friendly(e, "The layout couldn't be saved."));
      setNotice("Save failed");
    } finally {
      setSaving(false);
    }
  }

  async function saveSettings() {
    if (!board) return;
    setSaving(true);
    setNotice("Saving settings…");
    setError(null);
    try {
      const next = await api.updateDashboard(board.id, {
        name: metaName.trim(),
        description: metaDescription.trim() || null,
      });
      replaceBoard(next);
      setSettingsOpen(false);
      setNotice("All changes saved");
    } catch (e) {
      setError(friendly(e, "The dashboard settings couldn't be saved."));
      setNotice("Save failed");
    } finally {
      setSaving(false);
    }
  }

  async function removeBoard() {
    if (!board) return;
    setSaving(true);
    setError(null);
    try {
      await api.deleteDashboard(board.id);
      router.push("/dashboard");
    } catch (e) {
      setError(friendly(e, "The dashboard couldn't be deleted."));
      setSaving(false);
    }
  }

  async function switchDataset(datasetId: string) {
    if (!board || datasetId === board.dataset_id) return;
    const dataset = datasets.find((d) => d.id === datasetId);
    if (!dataset) return;
    if (
      !window.confirm(
        `Dashboards are scoped to one dataset. Create a new dashboard for “${dataset.name}”?`,
      )
    ) {
      return;
    }
    setSaving(true);
    try {
      const created = await api.createDashboard({
        dataset_id: dataset.id,
        name: `${board.name} · ${dataset.name}`,
      });
      router.push(`/dashboard/${created.id}`);
    } catch (e) {
      setError(friendly(e, "A new dashboard couldn't be created for that dataset."));
      setSaving(false);
    }
  }

  async function saveWidget(spec: DashboardWidgetSpec) {
    if (!board) return;
    setSaving(true);
    setNotice("Building widget…");
    setError(null);
    try {
      if (editingItem) {
        const updated = await api.updateDashboardWidget(board.id, editingItem.id, { widget: spec });
        setBoard((prev) =>
          prev ? { ...prev, items: prev.items.map((i) => (i.id === updated.id ? updated : i)) } : prev,
        );
      } else {
        const pos = nextPosition(board.items);
        const size = defaultSize(spec.widget_type);
        const created = await api.createDashboardWidget(board.id, {
          widget: spec,
          position_x: pos.x,
          position_y: pos.y,
          width: size.width,
          height: size.height,
        });
        setBoard((prev) => (prev ? { ...prev, items: [...prev.items, created] } : prev));
      }
      setWidgetEditorOpen(false);
      setEditingItem(null);
      setEditMode(true);
      setNotice("All changes saved");
    } catch (e) {
      setError(friendly(e, "The widget couldn't be saved. Check the metric and grouping."));
      setNotice("Save failed");
    } finally {
      setSaving(false);
    }
  }

  async function setFilters(filters: DashboardFilter[]) {
    if (!board) return;
    setSaving(true);
    setNotice("Applying filters…");
    setError(null);
    try {
      await api.updateDashboard(board.id, { filters });
      const next = await api.refreshDashboard(board.id);
      replaceBoard(next);
      setNotice("Filters applied to every widget");
    } catch (e) {
      setError(friendly(e, "The filters couldn't be applied."));
      setNotice("Filter failed");
    } finally {
      setSaving(false);
    }
  }

  async function openTemplates() {
    if (!board) return;
    setTemplatesOpen(true);
    setError(null);
    if (templates === null) {
      try {
        setTemplates(await api.listDashboardTemplates(board.dataset_id));
      } catch (e) {
        setTemplates([]);
        setError(friendly(e, "Templates couldn't be loaded."));
      }
    }
  }

  async function applyTemplate(template: DashboardTemplateSummary) {
    if (!board) return;
    setTemplateBusy(template.id);
    setError(null);
    try {
      const created = await api.createDashboardFromTemplate({
        dataset_id: board.dataset_id,
        template_id: template.id,
        name: `${template.name} · ${board.name}`,
      });
      setTemplatesOpen(false);
      router.push(`/dashboard/${created.id}`);
    } catch (e) {
      setError(friendly(e, "The template couldn't be applied to this dataset."));
      setTemplateBusy(null);
    }
  }

  async function exportFile(format: "csv" | "xlsx") {
    if (!board) return;
    setExportOpen(false);
    setSaving(true);
    setNotice(`Preparing ${format.toUpperCase()}…`);
    setError(null);
    try {
      const blob = await api.exportDashboard(board.id, format);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${board.name.replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "") || "dashboard"}.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice("Export downloaded");
    } catch (e) {
      setError(friendly(e, "The export couldn't be generated."));
      setNotice("Export failed");
    } finally {
      setSaving(false);
    }
  }

  async function askAI() {
    if (!board || !aiInput.trim() || aiBusy) return;
    const prompt = aiInput.trim();
    setAiInput("");
    setAiBusy(true);
    setError(null);
    setProposal(null);
    setAiMessages((prev) => [...prev, { role: "user", text: prompt }]);
    try {
      if (board.items.length === 0) {
        const next = await api.generateDashboardInto(board.id, prompt);
        replaceBoard(next);
        setEditMode(true);
        setAiMessages((prev) => [
          ...prev,
          {
            role: "assistant",
            text:
              next.items.length > 0
                ? `Built ${next.items.length} verified widget${next.items.length === 1 ? "" : "s"} from your description.`
                : "I couldn't build any supported widgets from that description.",
          },
          ...(next.warnings?.length
            ? [{ role: "assistant" as const, text: "I left out what this dataset can't answer.", warnings: next.warnings }]
            : []),
        ]);
      } else {
        const result = await api.proposeDashboardEdit(board.id, prompt);
        setProposal(result);
        setAiMessages((prev) => [
          ...prev,
          { role: "assistant", text: result.assistant_message, warnings: result.warnings },
        ]);
      }
    } catch (e) {
      setAiMessages((prev) => [
        ...prev,
        { role: "assistant", text: friendly(e, "Souly couldn't answer that request right now.") },
      ]);
    } finally {
      setAiBusy(false);
    }
  }

  async function applyProposal() {
    if (!board || !proposal) return;
    setAiBusy(true);
    setError(null);
    try {
      const next = await api.applyDashboardEdit(board.id, proposal);
      replaceBoard(next);
      setProposal(null);
      setNotice("All changes saved");
      setAiMessages((prev) => [
        ...prev,
        { role: "assistant", text: "Applied the reviewed changes. The dashboard is up to date." },
      ]);
    } catch (e) {
      setError(friendly(e, "The proposed changes couldn't be applied."));
    } finally {
      setAiBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-[1500px] space-y-5 px-5 py-8 lg:px-8" aria-busy="true">
        <Skeleton className="h-12 w-full rounded-xl" />
        <div className="grid grid-cols-1 gap-4 md:grid-cols-8 lg:grid-cols-12">
          <Skeleton className="h-32 rounded-xl md:col-span-3" />
          <Skeleton className="h-32 rounded-xl md:col-span-3" />
          <Skeleton className="h-64 rounded-xl md:col-span-8" />
        </div>
      </div>
    );
  }

  if (notFound) {
    return (
      <div className="mx-auto w-full max-w-3xl px-6 py-16 text-center">
        <h1 className="text-lg font-semibold">Dashboard not found</h1>
        <p className="mt-1 text-sm text-muted-foreground">It may have been deleted.</p>
        <Link href="/dashboard" className="mt-4 inline-block">
          <Button>Back to dashboards</Button>
        </Link>
      </div>
    );
  }

  if (loadError || !board) {
    return (
      <div className="mx-auto w-full max-w-3xl px-6 py-16 text-center">
        <h1 className="text-lg font-semibold">Something went wrong</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {loadError ?? "This dashboard could not be loaded."}
        </p>
        <Link href="/dashboard" className="mt-4 inline-block">
          <Button variant="outline">Back to dashboards</Button>
        </Link>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-[1500px] px-4 pb-12 pt-4 sm:px-6 lg:px-8">
      <header className="sticky top-0 z-30 -mx-4 border-b border-border bg-background/95 px-4 pb-3 pt-3 backdrop-blur sm:-mx-6 sm:px-6 lg:-mx-8 lg:px-8">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="size-3.5" aria-hidden /> Dashboards
          </Link>
          <span className="text-subtle-foreground">/</span>
          <h1 className="max-w-[42vw] truncate text-[15px] font-semibold tracking-[-0.02em] sm:max-w-none">
            {board.name}
          </h1>
          <span className="flex items-center gap-1 rounded-full border border-border bg-surface px-2 py-0.5 text-[11px] text-muted-foreground">
            <Check className="size-3 text-success" aria-hidden />
            {saving ? "Saving…" : notice}
          </span>
          <div className="ml-auto flex flex-wrap items-center gap-1.5">
            <label className="flex items-center gap-1.5 rounded-control border border-border bg-surface px-2 text-[11px] text-muted-foreground">
              <Database className="size-3.5" aria-hidden />
              <span className="sr-only">Dataset</span>
              <select
                value={board.dataset_id}
                onChange={(event) => void switchDataset(event.target.value)}
                className="h-8 max-w-40 bg-transparent text-[11px] text-foreground outline-none"
                aria-label="Dataset"
              >
                {datasets.length === 0 ? (
                  <option value={board.dataset_id}>{board.dataset_name}</option>
                ) : (
                  datasets.map((dataset) => (
                    <option key={dataset.id} value={dataset.id}>
                      {dataset.name}
                    </option>
                  ))
                )}
              </select>
            </label>
            <Button variant="ghost" size="sm" onClick={() => void refresh()} disabled={saving}>
              <RefreshCw className={cn("size-3.5", saving && "animate-spin")} aria-hidden />
              Refresh
            </Button>
            <div className="relative">
              <Button variant="ghost" size="sm" onClick={() => setExportOpen((v) => !v)}>
                <Download className="size-3.5" aria-hidden /> Export
              </Button>
              {exportOpen ? (
                <div className="absolute right-0 top-9 z-40 w-36 rounded-lg border border-border bg-surface p-1 shadow-menu">
                  <button
                    type="button"
                    className="w-full rounded-md px-2 py-1.5 text-left text-xs hover:bg-surface-muted"
                    onClick={() => void exportFile("csv")}
                  >
                    Download CSV
                  </button>
                  <button
                    type="button"
                    className="w-full rounded-md px-2 py-1.5 text-left text-xs hover:bg-surface-muted"
                    onClick={() => void exportFile("xlsx")}
                  >
                    Download Excel
                  </button>
                </div>
              ) : null}
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setDeleteConfirm(false);
                setSettingsOpen(true);
              }}
            >
              <Settings className="size-3.5" aria-hidden /> Settings
            </Button>
            <Button variant="outline" size="sm" onClick={() => void openTemplates()}>
              <LayoutGrid className="size-3.5" aria-hidden /> Templates
            </Button>
            <Button
              size="sm"
              onClick={() => {
                setEditingItem(null);
                setWidgetEditorOpen(true);
              }}
            >
              <Plus className="size-3.5" aria-hidden /> Add widget
            </Button>
            <Button
              variant={editMode ? "default" : "outline"}
              size="sm"
              onClick={() => setEditMode((v) => !v)}
            >
              {editMode ? <Check className="size-3.5" aria-hidden /> : <Pencil className="size-3.5" aria-hidden />}
              {editMode ? "Done" : "Edit"}
            </Button>
            <Button variant="ghost" size="icon" aria-label={aiOpen ? "Close AI assistant" : "Open AI assistant"} onClick={() => setAiOpen((v) => !v)}>
              {aiOpen ? <PanelRightClose className="size-4" aria-hidden /> : <PanelRightOpen className="size-4" aria-hidden />}
            </Button>
          </div>
        </div>
        {editMode ? (
          <p className="mt-2 text-[11px] text-muted-foreground">
            Drag cards to swap their position · use the arrows or resize controls for precise placement.
          </p>
        ) : null}
      </header>

      {error ? (
        <div role="alert" className="mt-4 flex items-start justify-between gap-3 rounded-lg border border-destructive/30 bg-destructive-muted px-3 py-2 text-xs text-destructive">
          <span>{error}</span>
          <button type="button" aria-label="Dismiss error" onClick={() => setError(null)}>
            <X className="size-3.5" aria-hidden />
          </button>
        </div>
      ) : null}

      {board.warnings?.length ? (
        <div className="mt-4 rounded-lg border border-warning/30 bg-warning-muted px-3 py-2 text-xs leading-5 text-warning">
          {board.warnings.map((warning) => (
            <p key={warning}>{warning}</p>
          ))}
        </div>
      ) : null}

      <div className="dashboard-studio mt-4" data-ai-open={aiOpen && board.items.length > 0}>
        <main className="min-w-0">
          <div className="mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2">
            <span className="flex items-center gap-1.5 text-[11px] font-medium text-muted-foreground">
              <Filter className="size-3.5" aria-hidden /> Filters
            </span>
            {(board.filters ?? []).map((filter, index) => (
              <span
                key={`${filter.column}-${filter.operator}-${index}`}
                className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-muted px-2 py-0.5 text-[11px]"
              >
                {filterLabel(filter)}
                <button
                  type="button"
                  aria-label={`Remove filter ${filterLabel(filter)}`}
                  onClick={() => {
                    const next = (board.filters ?? []).filter((_, i) => i !== index);
                    void setFilters(next);
                  }}
                  className="text-subtle-foreground hover:text-destructive"
                >
                  <X className="size-3" aria-hidden />
                </button>
              </span>
            ))}
            <Button variant="ghost" size="sm" className="h-7 px-2 text-[11px]" onClick={() => setFilterOpen(true)}>
              <Plus className="size-3" aria-hidden /> Add filter
            </Button>
            {(board.filters ?? []).length > 0 ? (
              <button
                type="button"
                className="ml-auto text-[11px] text-muted-foreground hover:text-foreground"
                onClick={() => void setFilters([])}
              >
                Clear all
              </button>
            ) : null}
          </div>

          {board.items.length === 0 ? (
            <DashboardEmptyState
              onGenerate={() => {
                setAiOpen(true);
                setAiInput("Create a dashboard with the most useful KPIs, trends and breakdowns for this dataset.");
              }}
              onAddWidget={() => {
                setEditingItem(null);
                setWidgetEditorOpen(true);
              }}
              onTemplate={() => void openTemplates()}
            />
          ) : (
            <DashboardGrid
              items={board.items}
              editMode={editMode}
              onMove={(item, dx, dy) => void move(item, dx, dy)}
              onResize={(item, dw, dh) => void resize(item, dw, dh)}
              onRemove={(item) => void remove(item)}
              onEdit={(item) => {
                setEditingItem(item);
                setWidgetEditorOpen(true);
              }}
              onDuplicate={(item) => void duplicate(item)}
              onDragStart={dragStart}
              onDrop={(event, item) => void drop(event, item)}
              onDragEnd={() => {
                setDragId(null);
                setDraggingId(null);
              }}
              draggingId={draggingId}
            />
          )}
        </main>

        {aiOpen && board.items.length > 0 ? (
          <AIPanel
            messages={aiMessages}
            input={aiInput}
            busy={aiBusy}
            proposal={proposal}
            onInput={setAiInput}
            onSend={() => void askAI()}
            onApply={() => void applyProposal()}
            onDiscard={() => setProposal(null)}
            onClose={() => setAiOpen(false)}
          />
        ) : null}
      </div>

      {aiOpen && board.items.length === 0 ? (
        <AIPanel
          className="mt-4"
          messages={aiMessages}
          input={aiInput}
          busy={aiBusy}
          proposal={proposal}
          onInput={setAiInput}
          onSend={() => void askAI()}
          onApply={() => void applyProposal()}
          onDiscard={() => setProposal(null)}
          onClose={() => setAiOpen(false)}
        />
      ) : null}

      <Modal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        title="Dashboard settings"
        description="Each dashboard is scoped to one dataset. Its widgets only read that dataset."
        footer={
          <>
            <Button variant="ghost" size="sm" onClick={() => setSettingsOpen(false)}>
              Cancel
            </Button>
            <Button size="sm" onClick={() => void saveSettings()} disabled={saving || !metaName.trim()}>
              Save changes
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="dashboard-name" className="text-xs font-medium">
              Name
            </label>
            <Input id="dashboard-name" value={metaName} onChange={(e) => setMetaName(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="dashboard-description" className="text-xs font-medium">
              Description
            </label>
            <textarea
              id="dashboard-description"
              value={metaDescription}
              onChange={(e) => setMetaDescription(e.target.value)}
              rows={3}
              className="w-full resize-none rounded-lg border border-border bg-surface px-3 py-2 text-sm outline-none focus:border-border-strong"
            />
          </div>
          <div className="rounded-lg border border-border bg-surface-muted/60 p-3 text-xs text-muted-foreground">
            <span className="font-medium text-foreground">Dataset</span>
            <p className="mt-0.5">{board.dataset_name}</p>
          </div>
          <div className="border-t border-border pt-3">
            {deleteConfirm ? (
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-xs text-muted-foreground">Delete this dashboard and its widgets?</p>
                <Button variant="destructive" size="sm" onClick={() => void removeBoard()} disabled={saving}>
                  <Trash2 className="size-3.5" aria-hidden /> Delete dashboard
                </Button>
                <Button variant="ghost" size="sm" onClick={() => setDeleteConfirm(false)}>
                  Cancel
                </Button>
              </div>
            ) : (
              <Button variant="ghost" size="sm" className="text-destructive" onClick={() => setDeleteConfirm(true)}>
                <Trash2 className="size-3.5" aria-hidden /> Delete dashboard
              </Button>
            )}
          </div>
        </div>
      </Modal>

      <WidgetEditorDialog
        open={widgetEditorOpen}
        onClose={() => {
          setWidgetEditorOpen(false);
          setEditingItem(null);
        }}
        item={editingItem}
        profile={profile}
        onSave={(spec) => void saveWidget(spec)}
        busy={saving}
      />

      <FilterDialog
        open={filterOpen}
        onClose={() => setFilterOpen(false)}
        profile={profile}
        onSave={(filter) => {
          setFilterOpen(false);
          void setFilters([...(board.filters ?? []), filter]);
        }}
        busy={saving}
      />

      <Modal
        open={templatesOpen}
        onClose={() => setTemplatesOpen(false)}
        title="Dashboard templates"
        description="Templates adapt to this dataset. Unsupported widgets are skipped, never faked."
        size="lg"
      >
        {templates === null ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" aria-hidden /> Loading templates…
          </p>
        ) : templates.length === 0 ? (
          <p className="text-sm text-muted-foreground">No templates are available for this dataset.</p>
        ) : (
          <ul className="grid gap-3 sm:grid-cols-2">
            {templates.map((template) => (
              <li key={template.id} className="rounded-xl border border-border p-4">
                <div className="flex items-start justify-between gap-2">
                  <h3 className="text-sm font-semibold">{template.name}</h3>
                  <span className="rounded-full bg-surface-muted px-2 py-0.5 text-[11px] text-muted-foreground">
                    {template.supported_widget_count} widgets
                  </span>
                </div>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">{template.description}</p>
                {template.warnings.length > 0 ? (
                  <ul className="mt-2 space-y-1 text-[11px] leading-4 text-warning">
                    {template.warnings.slice(0, 3).map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                  </ul>
                ) : null}
                <Button
                  variant="outline"
                  size="sm"
                  className="mt-3"
                  onClick={() => void applyTemplate(template)}
                  disabled={template.supported_widget_count === 0 || templateBusy !== null}
                >
                  {templateBusy === template.id ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
                  Use template
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Modal>
    </div>
  );
}

// ------------------------------------------------------------------ AI panel

interface AIMessage {
  role: "user" | "assistant";
  text: string;
  warnings?: string[];
}

function AIPanel({
  messages,
  input,
  busy,
  proposal,
  onInput,
  onSend,
  onApply,
  onDiscard,
  onClose,
  className,
}: {
  messages: AIMessage[];
  input: string;
  busy: boolean;
  proposal: DashboardEditProposal | null;
  onInput: (value: string) => void;
  onSend: () => void;
  onApply: () => void;
  onDiscard: () => void;
  onClose: () => void;
  className?: string;
}) {
  const quick = [
    "Add a monthly revenue trend",
    "Show only the last 6 months",
    "Replace the pie chart with a bar chart",
    "Add a region filter",
    "Explain the revenue decline",
  ];
  return (
    <aside className={cn("flex min-h-[28rem] flex-col rounded-2xl border border-border bg-surface shadow-panel", className)}>
      <div className="flex items-start justify-between gap-2 border-b border-border px-4 py-3">
        <div>
          <h2 className="flex items-center gap-1.5 text-sm font-semibold">
            <Sparkles className="size-4 text-accent" aria-hidden /> Souly assistant
          </h2>
          <p className="mt-0.5 text-[11px] text-muted-foreground">Ask, explain, or change the dashboard.</p>
        </div>
        <button type="button" aria-label="Close AI assistant" onClick={onClose} className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground">
          <X className="size-4" aria-hidden />
        </button>
      </div>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-4">
        {messages.length === 0 ? (
          <div className="rounded-xl border border-dashed border-border bg-surface-muted/50 p-3">
            <p className="text-xs leading-5 text-muted-foreground">
              Describe the dashboard you want, or ask Souly to change this one. Changes are proposed for your review first.
            </p>
          </div>
        ) : null}
        {messages.map((message, index) => (
          <div
            key={`${message.role}-${index}`}
            className={cn(
              "rounded-xl px-3 py-2 text-xs leading-5",
              message.role === "user"
                ? "ml-6 bg-accent text-accent-foreground"
                : "mr-2 border border-border bg-surface-muted/50 text-foreground",
            )}
          >
            <p className="whitespace-pre-wrap">{message.text}</p>
            {message.warnings?.length ? (
              <ul className="mt-1.5 space-y-1 border-t border-border/70 pt-1.5 text-[11px] leading-4 text-warning">
                {message.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            ) : null}
          </div>
        ))}
        {busy ? (
          <p className="flex items-center gap-2 text-xs text-muted-foreground" role="status">
            <Loader2 className="size-3.5 animate-spin" aria-hidden /> Souly is working through the specification…
          </p>
        ) : null}
        {proposal ? (
          <div className="rounded-xl border border-accent/30 bg-accent-muted/40 p-3">
            <p className="text-xs font-medium">Review changes</p>
            <ul className="mt-1.5 space-y-1 text-[11px] text-muted-foreground">
              {proposal.operations.length === 0 ? (
                <li>No dashboard changes were proposed.</li>
              ) : (
                proposal.operations.map((operation, index) => (
                  <li key={`${operation.op}-${index}`}>
                    {operation.op.replaceAll("_", " ")}
                    {operation.widget?.title ? `: ${operation.widget.title}` : operation.widget?.metric ? `: ${operation.widget.metric}` : ""}
                  </li>
                ))
              )}
            </ul>
            <div className="mt-2 flex gap-2">
              <Button size="sm" onClick={onApply} disabled={busy || proposal.operations.length === 0}>
                Apply changes
              </Button>
              <Button variant="ghost" size="sm" onClick={onDiscard} disabled={busy}>
                Discard
              </Button>
            </div>
          </div>
        ) : null}
      </div>
      <div className="border-t border-border p-3">
        <div className="mb-2 flex flex-wrap gap-1">
          {quick.slice(0, 3).map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="rounded-full border border-border px-2 py-0.5 text-[10px] text-muted-foreground hover:bg-surface-muted hover:text-foreground"
              onClick={() => onInput(prompt)}
            >
              {prompt}
            </button>
          ))}
        </div>
        <div className="flex items-end gap-2">
          <textarea
            value={input}
            onChange={(event) => onInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                onSend();
              }
            }}
            rows={3}
            placeholder="Ask Souly about this dashboard…"
            aria-label="Dashboard assistant prompt"
            className="min-h-16 flex-1 resize-none rounded-lg border border-border bg-surface px-2.5 py-2 text-xs outline-none focus:border-border-strong"
          />
          <Button size="icon" aria-label="Send dashboard prompt" onClick={onSend} disabled={busy || !input.trim()}>
            <Send className="size-3.5" aria-hidden />
          </Button>
        </div>
      </div>
    </aside>
  );
}

// -------------------------------------------------------------- widget editor

function WidgetEditorDialog({
  open,
  onClose,
  item,
  profile,
  onSave,
  busy,
}: {
  open: boolean;
  onClose: () => void;
  item: DashboardItemDetail | null;
  profile: DatasetProfileData | null;
  onSave: (spec: DashboardWidgetSpec) => void;
  busy: boolean;
}) {
  const existing = item ? specOf(item) : undefined;
  const numeric = React.useMemo(
    () => (profile?.column_profiles ?? []).filter((c) => ["integer", "float", "numeric"].includes(c.type)),
    [profile],
  );
  const dimensions = React.useMemo(
    () =>
      (profile?.column_profiles ?? []).filter(
        (c) => !["integer", "float", "numeric", "date", "datetime"].includes(c.type),
      ),
    [profile],
  );
  const dates = React.useMemo(
    () => (profile?.column_profiles ?? []).filter((c) => ["date", "datetime"].includes(c.type)),
    [profile],
  );
  const hasProfit = React.useMemo(
    () =>
      (profile?.column_profiles ?? []).some((c) => c.name === "revenue" && ["integer", "float", "numeric"].includes(c.type)) &&
      (profile?.column_profiles ?? []).some((c) => c.name === "cost" && ["integer", "float", "numeric"].includes(c.type)),
    [profile],
  );
  const metrics = React.useMemo(() => {
    const names = numeric.map((c) => c.name);
    return hasProfit ? [...names, "profit", "margin"] : names;
  }, [numeric, hasProfit]);

  const [type, setType] = React.useState<DashboardWidgetSpec["widget_type"]>(existing?.widget_type ?? "bar");
  const [title, setTitle] = React.useState(existing?.title ?? "");
  const [metric, setMetric] = React.useState(existing?.metric ?? metrics[0] ?? "*");
  const [aggregation, setAggregation] = React.useState<DashboardWidgetSpec["aggregation"]>(
    existing?.aggregation ?? "sum",
  );
  const [dimension, setDimension] = React.useState(existing?.dimension ?? dimensions[0]?.name ?? "");
  const [timeColumn, setTimeColumn] = React.useState(existing?.time_column ?? dates[0]?.name ?? "");
  const [granularity, setGranularity] = React.useState<DashboardWidgetSpec["time_granularity"]>(
    existing?.time_granularity ?? "month",
  );
  const [limit, setLimit] = React.useState(existing?.chart_configuration?.limit ?? (type === "line" || type === "area" ? 200 : 20));
  const [sort, setSort] = React.useState<"asc" | "desc">(existing?.chart_configuration?.sort ?? "desc");
  const [formError, setFormError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!open) return;
    setFormError(null);
    setType(existing?.widget_type ?? "bar");
    setTitle(existing?.title ?? "");
    setMetric(existing?.metric ?? metrics[0] ?? "*");
    setAggregation(existing?.aggregation ?? (metrics.length ? "sum" : "count"));
    setDimension(existing?.dimension ?? dimensions[0]?.name ?? "");
    setTimeColumn(existing?.time_column ?? dates[0]?.name ?? "");
    setGranularity(existing?.time_granularity ?? "month");
    setLimit(existing?.chart_configuration?.limit ?? (existing?.widget_type === "line" || existing?.widget_type === "area" ? 200 : 20));
    setSort(existing?.chart_configuration?.sort ?? "desc");
  }, [open, item?.id, existing, metrics, dimensions, dates]);

  const needsTime = type === "line" || type === "area";
  const needsDimension = type === "bar" || type === "pie" || type === "donut";

  function submit() {
    setFormError(null);
    if (!profile) {
      setFormError("The dataset profile is still loading.");
      return;
    }
    if (needsTime && !timeColumn) {
      setFormError("Choose a date column for a time series.");
      return;
    }
    if (needsDimension && !dimension) {
      setFormError("Choose a dimension for this chart.");
      return;
    }
    const resolvedAggregation = metric === "*" ? "count" : aggregation;
    const spec: DashboardWidgetSpec = {
      widget_type: type,
      title: title.trim() || null,
      metric: metric || "*",
      aggregation: resolvedAggregation,
      dimension: needsDimension || type === "table" ? dimension || null : null,
      time_column: needsTime ? timeColumn || null : null,
      time_granularity: needsTime ? granularity : "month",
      filters: existing?.filters ?? [],
      chart_configuration: {
        limit: Math.min(200, Math.max(1, limit)),
        sort,
        show_legend: true,
        stacked: false,
      },
    };
    onSave(spec);
  }

  const typeOptions: { value: DashboardWidgetSpec["widget_type"]; label: string }[] = [
    { value: "kpi", label: "KPI" },
    { value: "line", label: "Line" },
    { value: "bar", label: "Bar" },
    { value: "pie", label: "Pie" },
    { value: "donut", label: "Donut" },
    { value: "area", label: "Area" },
    { value: "table", label: "Table" },
  ];

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={item ? "Edit widget" : "Add widget"}
      description="The specification is validated against the dataset profile before SQL is generated and executed."
      size="lg"
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button size="sm" onClick={submit} disabled={busy}>
            {busy ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
            {item ? "Save widget" : "Add to dashboard"}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <label htmlFor="widget-type" className="text-xs font-medium">
            Visualization
          </label>
          <Select id="widget-type" value={type} onChange={(e) => setType(e.target.value as DashboardWidgetSpec["widget_type"])}>
            {typeOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </div>
        <div className="space-y-1.5">
          <label htmlFor="widget-title" className="text-xs font-medium">
            Title <span className="font-normal text-muted-foreground">(optional)</span>
          </label>
          <Input id="widget-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Monthly revenue" />
        </div>
        <div className="space-y-1.5">
          <label htmlFor="widget-metric" className="text-xs font-medium">
            Metric
          </label>
          <Select
            id="widget-metric"
            value={metric}
            onChange={(e) => {
              setMetric(e.target.value);
              if (e.target.value === "*") setAggregation("count");
            }}
          >
            {metrics.length === 0 ? <option value="*">Row count</option> : null}
            {metrics.map((name) => (
              <option key={name} value={name}>
                {name.replaceAll("_", " ")}
              </option>
            ))}
            <option value="*">Row count</option>
          </Select>
        </div>
        <div className="space-y-1.5">
          <label htmlFor="widget-aggregation" className="text-xs font-medium">
            Aggregation
          </label>
          <Select
            id="widget-aggregation"
            value={metric === "*" ? "count" : aggregation}
            onChange={(e) => setAggregation(e.target.value as DashboardWidgetSpec["aggregation"])}
            disabled={metric === "*"}
          >
            {["sum", "avg", "count", "count_distinct", "min", "max"].map((value) => (
              <option key={value} value={value}>
                {value.replaceAll("_", " ")}
              </option>
            ))}
          </Select>
        </div>
        {needsDimension || type === "table" ? (
          <div className="space-y-1.5">
            <label htmlFor="widget-dimension" className="text-xs font-medium">
              Dimension
            </label>
            <Select id="widget-dimension" value={dimension} onChange={(e) => setDimension(e.target.value)}>
              {type === "table" ? <option value="">No grouping (one row)</option> : null}
              {dimensions.map((column) => (
                <option key={column.name} value={column.name}>
                  {column.name.replaceAll("_", " ")}
                </option>
              ))}
            </Select>
          </div>
        ) : null}
        {needsTime ? (
          <>
            <div className="space-y-1.5">
              <label htmlFor="widget-time" className="text-xs font-medium">
                Date column
              </label>
              <Select id="widget-time" value={timeColumn} onChange={(e) => setTimeColumn(e.target.value)}>
                {dates.map((column) => (
                  <option key={column.name} value={column.name}>
                    {column.name}
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1.5">
              <label htmlFor="widget-granularity" className="text-xs font-medium">
                Time bucket
              </label>
              <Select
                id="widget-granularity"
                value={granularity}
                onChange={(e) => setGranularity(e.target.value as DashboardWidgetSpec["time_granularity"])}
              >
                {["day", "week", "month", "quarter", "year"].map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </Select>
            </div>
          </>
        ) : null}
        <div className="space-y-1.5">
          <label htmlFor="widget-limit" className="text-xs font-medium">
            Row limit
          </label>
          <Input
            id="widget-limit"
            type="number"
            min={1}
            max={200}
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value) || 20)}
          />
        </div>
        <div className="space-y-1.5">
          <label htmlFor="widget-sort" className="text-xs font-medium">
            Sort
          </label>
          <Select id="widget-sort" value={sort} onChange={(e) => setSort(e.target.value as "asc" | "desc")}>
            <option value="desc">Highest first</option>
            <option value="asc">Lowest first</option>
          </Select>
        </div>
      </div>
      {formError ? (
        <p role="alert" className="mt-3 text-xs text-destructive">
          {formError}
        </p>
      ) : null}
      {metrics.length === 0 ? (
        <p className="mt-3 text-xs text-warning">
          This dataset has no numeric metric. You can still build a row-count KPI or table.
        </p>
      ) : null}
    </Modal>
  );
}

// --------------------------------------------------------------- filter editor

function FilterDialog({
  open,
  onClose,
  profile,
  onSave,
  busy,
}: {
  open: boolean;
  onClose: () => void;
  profile: DatasetProfileData | null;
  onSave: (filter: DashboardFilter) => void;
  busy: boolean;
}) {
  const columns = profile?.column_profiles ?? [];
  const [column, setColumn] = React.useState(columns[0]?.name ?? "");
  const [operator, setOperator] = React.useState<DashboardFilterOperator>("eq");
  const [value, setValue] = React.useState("");
  const [formError, setFormError] = React.useState<string | null>(null);
  const selected = columns.find((c) => c.name === column);

  React.useEffect(() => {
    if (open) {
      setColumn(columns[0]?.name ?? "");
      setOperator("eq");
      setValue("");
      setFormError(null);
    }
    // The column list only changes when the dashboard loads a new profile.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, columns.length]);

  function save() {
    setFormError(null);
    if (!column) {
      setFormError("Choose a column.");
      return;
    }
    if (!selected) {
      setFormError("That column isn't in this dataset.");
      return;
    }
    let parsed: unknown = value;
    if (operator === "in" || operator === "between") {
      const parts = value.split(",").map((part) => part.trim()).filter(Boolean);
      if (operator === "between" && parts.length !== 2) {
        setFormError("Between needs two comma-separated values.");
        return;
      }
      if (operator === "in" && parts.length === 0) {
        setFormError("Enter at least one comma-separated value.");
        return;
      }
      parsed = parts.map((part) =>
        ["integer", "float", "numeric"].includes(selected.type) ? Number(part) : part,
      );
    } else if (operator !== "is_null" && operator !== "not_null") {
      parsed = ["integer", "float", "numeric"].includes(selected.type) ? Number(value) : value;
      if (selected.type === "boolean") parsed = value === "true";
    }
    onSave({
      column,
      operator,
      value: operator === "is_null" || operator === "not_null" ? null : parsed,
    });
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add dashboard filter"
      description="Global filters apply to every widget when the dashboard refreshes."
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button size="sm" onClick={save} disabled={busy || columns.length === 0}>
            Apply filter
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <div className="space-y-1.5">
          <label htmlFor="filter-column" className="text-xs font-medium">
            Column
          </label>
          <Select id="filter-column" value={column} onChange={(e) => setColumn(e.target.value)}>
            {columns.map((c) => (
              <option key={c.name} value={c.name}>
                {c.name} ({c.type})
              </option>
            ))}
          </Select>
        </div>
        <div className="space-y-1.5">
          <label htmlFor="filter-operator" className="text-xs font-medium">
            Condition
          </label>
          <Select
            id="filter-operator"
            value={operator}
            onChange={(e) => setOperator(e.target.value as DashboardFilterOperator)}
          >
            <option value="eq">equals</option>
            <option value="neq">does not equal</option>
            <option value="gt">greater than</option>
            <option value="gte">greater than or equal</option>
            <option value="lt">less than</option>
            <option value="lte">less than or equal</option>
            <option value="in">is one of</option>
            <option value="between">between</option>
            <option value="is_null">is empty</option>
            <option value="not_null">is not empty</option>
          </Select>
        </div>
        {operator !== "is_null" && operator !== "not_null" ? (
          <div className="space-y-1.5">
            <label htmlFor="filter-value" className="text-xs font-medium">
              Value
            </label>
            <Input
              id="filter-value"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              placeholder={operator === "between" || operator === "in" ? "Comma-separated values" : "Value"}
            />
          </div>
        ) : null}
        {formError ? (
          <p role="alert" className="text-xs text-destructive">
            {formError}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
