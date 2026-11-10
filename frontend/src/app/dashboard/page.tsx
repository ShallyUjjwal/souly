"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowUpRight, LayoutGrid, Loader2, Plus, Trash2 } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { DashboardSummary, Dataset } from "@/lib/types";
import { formatRelativeDate } from "@/lib/format";
import { PageHeader } from "@/components/ui/page-header";
import { SearchInput } from "@/components/ui/search-input";
import { Select } from "@/components/ui/select";
import { Modal } from "@/components/ui/overlays";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

type SortKey = "recent" | "name" | "items";

const SORT_LABELS: Record<SortKey, string> = {
  recent: "Recently updated",
  name: "Name (A–Z)",
  items: "Most blocks",
};

export default function DashboardsPage() {
  const router = useRouter();
  const [boards, setBoards] = React.useState<DashboardSummary[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadToken, setReloadToken] = React.useState(0);
  const [query, setQuery] = React.useState("");
  const [sort, setSort] = React.useState<SortKey>("recent");

  const [createOpen, setCreateOpen] = React.useState(false);
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [selectedDataset, setSelectedDataset] = React.useState("");
  const [name, setName] = React.useState("");
  const [creating, setCreating] = React.useState(false);
  const [createError, setCreateError] = React.useState<string | null>(null);
  const [deletingId, setDeletingId] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    setBoards(null);
    api
      .listDashboards()
      .then((list) => alive && setBoards(list))
      .catch(() => alive && setError("We couldn't load your dashboards. Please try again."));
    return () => {
      alive = false;
    };
  }, [reloadToken]);

  const visible = React.useMemo(() => {
    const needle = query.trim().toLowerCase();
    const list = (boards ?? []).filter(
      (board) =>
        !needle ||
        board.name.toLowerCase().includes(needle) ||
        (board.description ?? "").toLowerCase().includes(needle),
    );
    return [...list].sort((a, b) => {
      if (sort === "name") return a.name.localeCompare(b.name);
      if (sort === "items") return b.item_count - a.item_count;
      return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime();
    });
  }, [boards, query, sort]);

  async function openCreate() {
    setCreateOpen(true);
    setCreateError(null);
    if (datasets === null) {
      try {
        const all = await api.listDatasets();
        const ready = all.filter((d) => d.status === "ready");
        setDatasets(ready);
        setSelectedDataset(ready[0]?.id ?? "");
      } catch {
        setDatasets([]);
      }
    }
  }

  async function handleCreate() {
    if (!selectedDataset || creating) return;
    setCreating(true);
    setCreateError(null);
    try {
      const created = await api.createDashboard({
        dataset_id: selectedDataset,
        name: name.trim() || "Untitled board",
      });
      router.push(`/dashboard/${created.id}`);
    } catch (e) {
      setCreateError(
        e instanceof ApiError ? e.friendlyMessage : "The dashboard couldn't be created.",
      );
      setCreating(false);
    }
  }

  async function handleDelete(board: DashboardSummary) {
    if (deletingId) return;
    if (!window.confirm(`Delete “${board.name}”? Its blocks will be removed.`)) return;
    setDeletingId(board.id);
    try {
      await api.deleteDashboard(board.id);
      setBoards((prev) => prev?.filter((b) => b.id !== board.id) ?? null);
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The dashboard couldn't be deleted.");
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Workspace"
        title="Dashboards"
        description="Boards of verified analyses — organized, persistent, and always connected to their evidence."
        actions={
          <Button onClick={() => void openCreate()}>
            <Plus aria-hidden />
            New dashboard
          </Button>
        }
      />

      {error ? (
        <ErrorState
          className="mt-8"
          title="Dashboards couldn't be loaded"
          description={error}
          onRetry={() => setReloadToken((token) => token + 1)}
        />
      ) : boards === null ? (
        <LoadingState className="mt-8" label="Loading dashboards" rows={3} />
      ) : boards.length === 0 ? (
        <EmptyState
          className="mt-8"
          icon={<LayoutGrid aria-hidden />}
          title="No dashboards yet"
          description="Ask a question, then use “Add to Board” on a completed analysis to start collecting verified results here."
          action={
            <Button variant="outline" onClick={() => void openCreate()}>
              <Plus aria-hidden />
              New dashboard
            </Button>
          }
        />
      ) : (
        <>
          <div className="mt-8 flex flex-col gap-3 border-b border-border pb-5 sm:flex-row sm:items-center">
            <SearchInput
              className="w-full sm:max-w-xs"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search dashboards…"
              aria-label="Search dashboards"
            />
            <Select
              aria-label="Sort dashboards"
              value={sort}
              onChange={(event) => setSort(event.target.value as SortKey)}
              wrapperClassName="sm:max-w-48"
            >
              {(Object.keys(SORT_LABELS) as SortKey[]).map((key) => (
                <option key={key} value={key}>
                  {SORT_LABELS[key]}
                </option>
              ))}
            </Select>
            <p className="text-xs text-subtle-foreground sm:ml-auto" aria-live="polite">
              {visible.length} of {boards.length}
            </p>
          </div>

          {visible.length === 0 ? (
            <EmptyState
              className="mt-8"
              icon={<LayoutGrid aria-hidden />}
              title="No dashboards match that search"
              description="Try a different name, or clear the search to see every board."
              action={
                <Button variant="outline" size="sm" onClick={() => setQuery("")}>
                  Clear search
                </Button>
              }
            />
          ) : (
            <ul className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {visible.map((board) => (
                <li key={board.id} className="group relative">
                  <Card className="h-full transition-colors hover:border-border-strong">
                    <Link href={`/dashboard/${board.id}`} className="flex h-full flex-col p-5">
                      <div className="flex items-start justify-between gap-3">
                        <h2 className="min-w-0 truncate text-[13px] font-semibold tracking-[-0.01em]">
                          {board.name}
                        </h2>
                        <span className="shrink-0 rounded-full bg-surface-muted px-2 py-0.5 text-[11px] tabular-nums text-muted-foreground">
                          {board.item_count} block{board.item_count === 1 ? "" : "s"}
                        </span>
                      </div>
                      <p className="mt-1.5 line-clamp-2 min-h-8 text-xs leading-4 text-muted-foreground">
                        {board.description ?? "No description"}
                      </p>
                      <p className="mt-auto pt-4 text-[11px] text-subtle-foreground">
                        Updated {formatRelativeDate(board.updated_at)}
                      </p>
                    </Link>
                  </Card>
                  <div className="absolute bottom-3 right-3 flex items-center gap-1">
                    <Link
                      href={`/dashboard/${board.id}`}
                      aria-label={`Open ${board.name}`}
                      className="rounded p-1.5 text-subtle-foreground transition-colors hover:bg-surface-muted hover:text-foreground"
                    >
                      <ArrowUpRight className="size-3.5" aria-hidden />
                    </Link>
                    <button
                      type="button"
                      aria-label={`Delete ${board.name}`}
                      disabled={deletingId === board.id}
                      onClick={() => void handleDelete(board)}
                      className="rounded p-1.5 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-destructive focus-visible:opacity-100 disabled:opacity-50 group-hover:opacity-100"
                    >
                      {deletingId === board.id ? (
                        <Loader2 className="size-3.5 animate-spin" aria-hidden />
                      ) : (
                        <Trash2 className="size-3.5" aria-hidden />
                      )}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New dashboard"
        description="A board collects verified analyses from one dataset."
        footer={
          <>
            <Button variant="ghost" size="sm" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              onClick={() => void handleCreate()}
              disabled={!selectedDataset || creating}
            >
              {creating ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
              Create dashboard
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="board-name" className="text-xs font-medium text-foreground">
              Board name
            </label>
            <Input
              id="board-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="e.g. Revenue Overview"
            />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="board-dataset" className="text-xs font-medium text-foreground">
              Dataset
            </label>
            {datasets === null ? (
              <p className="text-xs text-muted-foreground">Loading datasets…</p>
            ) : datasets.length === 0 ? (
              <p className="text-xs leading-5 text-muted-foreground">
                No ready datasets yet — upload one first on the{" "}
                <Link href="/datasets" className="underline">
                  datasets page
                </Link>
                .
              </p>
            ) : (
              <Select
                id="board-dataset"
                value={selectedDataset}
                onChange={(event) => setSelectedDataset(event.target.value)}
              >
                {datasets.map((dataset) => (
                  <option key={dataset.id} value={dataset.id}>
                    {dataset.name}
                  </option>
                ))}
              </Select>
            )}
          </div>
          {createError ? (
            <p role="alert" className="text-xs text-destructive">
              {createError}
            </p>
          ) : null}
        </div>
      </Modal>
    </div>
  );
}
