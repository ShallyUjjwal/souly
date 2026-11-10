"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowUpRight, Loader2, Network, Plus, Trash2 } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { DataModelSummary, Dataset } from "@/lib/types";
import { formatCompact, formatRelativeDate } from "@/lib/format";
import { PageHeader } from "@/components/ui/page-header";
import { SearchInput } from "@/components/ui/search-input";
import { Modal } from "@/components/ui/overlays";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Data Workspace — Data Models. Models GROUP existing datasets; they never
 * replace them, and every table stays independently analyzable.
 */
export default function DataModelsPage() {
  const router = useRouter();
  const [models, setModels] = React.useState<DataModelSummary[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadToken, setReloadToken] = React.useState(0);
  const [query, setQuery] = React.useState("");

  const [createOpen, setCreateOpen] = React.useState(false);
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [selected, setSelected] = React.useState<Set<string>>(new Set());
  const [name, setName] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [creating, setCreating] = React.useState(false);
  const [createError, setCreateError] = React.useState<string | null>(null);
  const [deletingId, setDeletingId] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    setModels(null);
    api
      .listDataModels()
      .then((list) => alive && setModels(list))
      .catch(() => alive && setError("We couldn't load your data models. Please try again."));
    return () => {
      alive = false;
    };
  }, [reloadToken]);

  const visible = React.useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return models ?? [];
    return (models ?? []).filter(
      (model) =>
        model.name.toLowerCase().includes(needle) ||
        (model.description ?? "").toLowerCase().includes(needle),
    );
  }, [models, query]);

  async function openCreate() {
    setCreateOpen(true);
    setCreateError(null);
    if (datasets === null) {
      try {
        const all = await api.listDatasets();
        const ready = all.filter((d) => d.status === "ready");
        setDatasets(ready);
      } catch {
        setDatasets([]);
      }
    }
  }

  function toggle(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function handleCreate() {
    if (creating) return;
    setCreating(true);
    setCreateError(null);
    try {
      const created = await api.createDataModel({
        name: name.trim() || "Untitled model",
        ...(description.trim() ? { description: description.trim() } : {}),
        dataset_ids: [...selected],
      });
      router.push(`/models/${created.id}`);
    } catch (e) {
      setCreateError(
        e instanceof ApiError ? e.friendlyMessage : "The model couldn't be created.",
      );
      setCreating(false);
    }
  }

  async function handleDelete(model: DataModelSummary) {
    if (deletingId) return;
    if (!window.confirm(`Delete the model “${model.name}”? The underlying datasets stay.`)) {
      return;
    }
    setDeletingId(model.id);
    try {
      await api.deleteDataModel(model.id);
      setModels((prev) => prev?.filter((m) => m.id !== model.id) ?? null);
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The model couldn't be deleted.");
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Data"
        title="Data Models"
        description="Group related tables and let Souly join them safely for cross-table questions. Models never change the datasets beneath them."
        actions={
          <Button onClick={() => void openCreate()}>
            <Plus aria-hidden />
            New model
          </Button>
        }
      />

      {error ? (
        <ErrorState
          className="mt-8"
          title="Data models couldn't be loaded"
          description={error}
          onRetry={() => setReloadToken((token) => token + 1)}
        />
      ) : models === null ? (
        <LoadingState className="mt-8" label="Loading data models" rows={3} />
      ) : models.length === 0 ? (
        <EmptyState
          className="mt-8"
          icon={<Network aria-hidden />}
          title="No data models yet"
          description="Analyzing a single table needs no model. Create one when you want to ask questions across several related tables."
          action={
            <Button variant="outline" onClick={() => void openCreate()}>
              <Plus aria-hidden />
              New model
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
              placeholder="Search models…"
              aria-label="Search data models"
            />
            <p className="text-xs text-subtle-foreground sm:ml-auto" aria-live="polite">
              {visible.length} model{visible.length === 1 ? "" : "s"}
            </p>
          </div>

          {visible.length === 0 ? (
            <EmptyState
              className="mt-8"
              icon={<Network aria-hidden />}
              title="No models match that search"
              description="Try a different name, or clear the search to see all models."
              action={
                <Button variant="outline" size="sm" onClick={() => setQuery("")}>
                  Clear search
                </Button>
              }
            />
          ) : (
            <ul className="mt-6 divide-y divide-border/70 overflow-hidden rounded-panel border border-border bg-surface shadow-panel">
              {visible.map((model) => (
                <li
                  key={model.id}
                  className="group flex items-center gap-3 px-4 py-3.5 transition-colors hover:bg-surface-muted/40 sm:px-5"
                >
                  <span className="hidden size-8 shrink-0 items-center justify-center rounded-lg border border-border bg-surface-raised text-subtle-foreground sm:flex">
                    <Network className="size-3.5" aria-hidden />
                  </span>
                  <Link href={`/models/${model.id}`} className="min-w-0 flex-1 rounded-sm">
                    <span className="block truncate text-[13px] font-medium group-hover:text-accent">
                      {model.name}
                    </span>
                    <span className="mt-0.5 block truncate text-xs text-muted-foreground">
                      {model.description ?? "No description"}
                    </span>
                    <span className="mt-1 block truncate text-[11px] tabular-nums text-subtle-foreground">
                      {model.table_count} {model.table_count === 1 ? "table" : "tables"} ·{" "}
                      {model.relationship_count}{" "}
                      {model.relationship_count === 1 ? "relationship" : "relationships"} ·
                      updated {formatRelativeDate(model.updated_at)}
                    </span>
                  </Link>
                  <Link
                    href={`/models/${model.id}`}
                    aria-label={`Open ${model.name}`}
                    className="rounded p-1.5 text-subtle-foreground transition-colors hover:bg-surface-muted hover:text-foreground"
                  >
                    <ArrowUpRight className="size-3.5" aria-hidden />
                  </Link>
                  <button
                    type="button"
                    aria-label={`Delete ${model.name}`}
                    onClick={() => void handleDelete(model)}
                    disabled={deletingId === model.id}
                    className="rounded p-1.5 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-destructive focus-visible:opacity-100 disabled:opacity-50 group-hover:opacity-100"
                  >
                    {deletingId === model.id ? (
                      <Loader2 className="size-3.5 animate-spin" aria-hidden />
                    ) : (
                      <Trash2 className="size-3.5" aria-hidden />
                    )}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New data model"
        description="Choose the tables this model should reason across."
        footer={
          <>
            <Button variant="ghost" size="sm" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              onClick={() => void handleCreate()}
              disabled={creating || selected.size === 0}
            >
              {creating ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
              Create model
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="model-name" className="text-xs font-medium text-foreground">
              Model name
            </label>
            <Input
              id="model-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Sales Analysis Model"
            />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="model-description" className="text-xs font-medium text-foreground">
              Description <span className="text-subtle-foreground">(optional)</span>
            </label>
            <Input
              id="model-description"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="What these tables describe together"
            />
          </div>
          <fieldset className="space-y-2">
            <legend className="text-xs font-medium text-foreground">Tables</legend>
            {datasets === null ? (
              <Skeleton className="h-20 w-full" />
            ) : datasets.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                No ready datasets yet — upload tables first.
              </p>
            ) : (
              <ul className="max-h-56 space-y-0.5 overflow-y-auto rounded-control border border-border p-1">
                {datasets.map((dataset) => (
                  <li key={dataset.id}>
                    <label className="flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-1.5 text-xs hover:bg-surface-muted">
                      <input
                        type="checkbox"
                        checked={selected.has(dataset.id)}
                        onChange={() => toggle(dataset.id)}
                        aria-label={`Include ${dataset.name}`}
                        className="size-3.5 accent-[var(--accent)]"
                      />
                      <span className="min-w-0 flex-1 truncate font-medium text-foreground">
                        {dataset.name}
                      </span>
                      <span className="shrink-0 tabular-nums text-subtle-foreground">
                        {formatCompact(dataset.row_count)} rows
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            )}
          </fieldset>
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
