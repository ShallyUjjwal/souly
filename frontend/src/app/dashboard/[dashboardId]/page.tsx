"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Check, FileText, Loader2, Pencil } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { DashboardDetail, DashboardItemDetail } from "@/lib/types";
import {
  DashboardEmptyState,
  DashboardGrid,
} from "@/components/dashboards/dashboard-components";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

export default function DashboardBoardPage() {
  const params = useParams<{ dashboardId: string }>();
  const [board, setBoard] = React.useState<DashboardDetail | null>(null);
  const [notFound, setNotFound] = React.useState(false);
  const [loadError, setLoadError] = React.useState<string | null>(null);

  const [editMode, setEditMode] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [editError, setEditError] = React.useState<string | null>(null);

  const [editingMeta, setEditingMeta] = React.useState(false);
  const [metaName, setMetaName] = React.useState("");
  const [metaDescription, setMetaDescription] = React.useState("");
  const [creatingReport, setCreatingReport] = React.useState(false);
  const [reportError, setReportError] = React.useState<string | null>(null);

  /** One click: convert this board into a report (analysis references map over). */
  async function createReportFromBoard() {
    if (!board || creatingReport) return;
    setCreatingReport(true);
    setReportError(null);
    try {
      const created = await api.createReportFromDashboard({
        dashboard_id: board.id,
        name: `${board.name} Report`,
      });
      window.location.assign(`/reports/${created.id}`);
    } catch (e) {
      setReportError(
        e instanceof ApiError ? e.friendlyMessage : "The report couldn't be created from this board.",
      );
      setCreatingReport(false);
    }
  }

  React.useEffect(() => {
    let alive = true;
    setBoard(null);
    setNotFound(false);
    setLoadError(null);
    api
      .getDashboard(params.dashboardId)
      .then((b) => alive && setBoard(b))
      .catch((e) => {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 404) setNotFound(true);
        else setLoadError(e instanceof ApiError ? e.friendlyMessage : "Something went wrong loading this board.");
      });
    return () => {
      alive = false;
    };
  }, [params.dashboardId]);

  async function patchItem(item: DashboardItemDetail, input: Record<string, unknown>) {
    if (!board) return;
    setSaving(true);
    setEditError(null);
    // Optimistic update; rolled back if the server rejects the change.
    setBoard({
      ...board,
      items: board.items.map((i) =>
        i.id === item.id ? { ...i, ...(input as Partial<DashboardItemDetail>) } : i,
      ),
    });
    try {
      const updated = await api.updateDashboardItem(board.id, item.id, input);
      setBoard((prev) =>
        prev
          ? {
              ...prev,
              items: prev.items.map((i) => (i.id === updated.id ? updated : i)),
            }
          : prev,
      );
    } catch (e) {
      setBoard((prev) =>
        prev ? { ...prev, items: prev.items.map((i) => (i.id === item.id ? item : i)) } : prev,
      );
      setEditError(e instanceof ApiError ? e.friendlyMessage : "The change couldn't be saved.");
    } finally {
      setSaving(false);
    }
  }

  async function handleMove(item: DashboardItemDetail, dx: number, dy: number) {
    if (!board) return;
    const maxX = 12 - item.width; // desktop 12-column grid
    const next = {
      position_x: Math.min(Math.max(0, item.position_x + dx), Math.max(0, maxX)),
      position_y: Math.max(0, item.position_y + dy),
    };
    await patchItem(item, next);
  }

  async function handleResize(item: DashboardItemDetail, dw: number, dh: number) {
    const next = {
      width: Math.min(12, Math.max(2, item.width + dw)),
      height: Math.min(12, Math.max(1, item.height + dh)),
    };
    await patchItem(item, next);
  }

  async function handleRemove(item: DashboardItemDetail) {
    if (!board) return;
    const snapshot = board;
    setBoard({ ...board, items: board.items.filter((i) => i.id !== item.id) });
    try {
      await api.removeDashboardItem(board.id, item.id);
    } catch (e) {
      setBoard(snapshot);
      setEditError(e instanceof ApiError ? e.friendlyMessage : "The item couldn't be removed.");
    }
  }

  async function saveMeta() {
    if (!board) return;
    setSaving(true);
    try {
      const updated = await api.updateDashboard(board.id, {
        name: metaName.trim(),
        description: metaDescription,
      });
      setBoard(updated);
      setEditingMeta(false);
    } catch (e) {
      setEditError(e instanceof ApiError ? e.friendlyMessage : "The board couldn't be updated.");
    } finally {
      setSaving(false);
    }
  }

  if (notFound) {
    return (
      <div className="mx-auto w-full max-w-3xl px-6 py-16 text-center lg:px-10">
        <h1 className="text-lg font-semibold">Dashboard not found</h1>
        <p className="mt-1 text-sm text-muted-foreground">It may have been deleted.</p>
        <Link href="/dashboard" className="mt-4 inline-block">
          <Button>Back to dashboards</Button>
        </Link>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="mx-auto w-full max-w-3xl px-6 py-16 text-center lg:px-10">
        <h1 className="text-lg font-semibold">Something went wrong</h1>
        <p className="mt-1 text-sm text-muted-foreground">{loadError}</p>
        <Link href="/dashboard" className="mt-4 inline-block">
          <Button variant="outline">Back to dashboards</Button>
        </Link>
      </div>
    );
  }

  if (!board) {
    return (
      <div className="mx-auto w-full max-w-6xl space-y-6 px-6 py-10 lg:px-10" aria-busy="true">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-4 w-96" />
        <div className="grid grid-cols-1 gap-4 md:grid-cols-8 lg:grid-cols-12">
          <Skeleton className="h-40 rounded-xl md:col-span-4" />
          <Skeleton className="h-40 rounded-xl md:col-span-4" />
          <Skeleton className="h-64 rounded-xl md:col-span-8" />
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <Link
        href="/dashboard"
        className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft className="size-3.5" aria-hidden />
        Dashboards
      </Link>

      <header className="mt-4 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 max-w-2xl">
          {editingMeta ? (
            <div className="space-y-2">
              <input
                value={metaName}
                onChange={(e) => setMetaName(e.target.value)}
                aria-label="Board name"
                className="w-full max-w-md rounded-lg border border-border bg-surface px-3 py-1.5 text-lg font-semibold outline-none focus:border-border-strong"
              />
              <textarea
                value={metaDescription}
                onChange={(e) => setMetaDescription(e.target.value)}
                aria-label="Board description"
                rows={2}
                className="w-full max-w-md resize-none rounded-lg border border-border bg-surface px-3 py-1.5 text-sm outline-none focus:border-border-strong"
              />
              <div className="flex gap-2">
                <Button size="sm" onClick={() => void saveMeta()} disabled={saving || !metaName.trim()}>
                  Save
                </Button>
                <Button variant="ghost" size="sm" onClick={() => setEditingMeta(false)}>
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-page font-semibold tracking-[-0.035em]">{board.name}</h1>
                <button
                  type="button"
                  aria-label="Edit board name and description"
                  onClick={() => {
                    setMetaName(board.name);
                    setMetaDescription(board.description ?? "");
                    setEditingMeta(true);
                  }}
                  className="rounded p-1 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-foreground focus-visible:opacity-100 group-hover:opacity-100 [body:hover_&]:opacity-60"
                >
                  <Pencil className="size-3.5" aria-hidden />
                </button>
              </div>
              {board.description ? (
                <p className="mt-1 max-w-2xl text-sm text-muted-foreground">{board.description}</p>
              ) : null}
            </>
          )}
          <p className="mt-1 text-xs text-subtle-foreground">
            Dataset · {board.dataset_name}
          </p>
        </div>

        <div className="flex items-center gap-2">
          {creatingReport ? (
            <span className="flex items-center gap-1.5 text-xs text-subtle-foreground" role="status">
              <Loader2 className="size-3.5 animate-spin" aria-hidden /> Creating report…
            </span>
          ) : (
            <Button variant="outline" size="sm" onClick={() => void createReportFromBoard()}>
              <FileText aria-hidden />
              Create report
            </Button>
          )}
          {saving ? (
            <span className="flex items-center gap-1.5 text-xs text-subtle-foreground" role="status">
              <Loader2 className="size-3.5 animate-spin" aria-hidden /> Saving…
            </span>
          ) : null}
          {editMode ? (
            <Button variant="outline" size="sm" onClick={() => setEditMode(false)}>
              <Check aria-hidden />
              Done
            </Button>
          ) : (
            <Button variant="outline" size="sm" onClick={() => setEditMode(true)}>
              <Pencil aria-hidden />
              Edit Board
            </Button>
          )}
        </div>
      </header>

      {editError ? (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {editError}
        </p>
      ) : null}

      {reportError ? (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {reportError}
        </p>
      ) : null}

      <div className="mt-8">
        {board.items.length === 0 ? (
          <DashboardEmptyState />
        ) : (
          <DashboardGrid
            items={board.items}
            editMode={editMode}
            onMove={(item, dx, dy) => void handleMove(item, dx, dy)}
            onResize={(item, dw, dh) => void handleResize(item, dw, dh)}
            onRemove={(item) => void handleRemove(item)}
          />
        )}
      </div>
    </div>
  );
}
