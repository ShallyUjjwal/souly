"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowUpRight, Loader2, Plus, SearchCheck, Square } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type {
  AnalystInvestigationSummary,
  DataModelSummary,
  Dataset,
} from "@/lib/types";
import { formatRelativeDate } from "@/lib/format";
import { PageHeader } from "@/components/ui/page-header";
import { SearchInput } from "@/components/ui/search-input";
import { Select } from "@/components/ui/select";
import { Modal } from "@/components/ui/overlays";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { statusBadgeVariant } from "@/components/analyst/investigation-status";

function statusLabel(status: AnalystInvestigationSummary["status"]): string {
  return status.replaceAll("_", " ");
}

export default function AnalystPage() {
  const router = useRouter();
  const [investigations, setInvestigations] = React.useState<
    AnalystInvestigationSummary[] | null
  >(null);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadToken, setReloadToken] = React.useState(0);
  const [query, setQuery] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState("all");

  const [createOpen, setCreateOpen] = React.useState(false);
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [models, setModels] = React.useState<DataModelSummary[] | null>(null);
  const [sourceKind, setSourceKind] = React.useState<"dataset" | "data_model">("dataset");
  const [selectedSource, setSelectedSource] = React.useState("");
  const [title, setTitle] = React.useState("");
  const [goal, setGoal] = React.useState("");
  const [creating, setCreating] = React.useState(false);
  const [createError, setCreateError] = React.useState<string | null>(null);
  const [cancellingId, setCancellingId] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    setInvestigations(null);
    api
      .listInvestigations()
      .then((list) => alive && setInvestigations(list))
      .catch(() =>
        alive && setError("We couldn't load your investigations. Please try again."),
      );
    return () => {
      alive = false;
    };
  }, [reloadToken]);

  const visible = React.useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (investigations ?? []).filter((inv) => {
      if (statusFilter !== "all" && inv.status !== statusFilter) return false;
      if (!needle) return true;
      return (
        (inv.title ?? "").toLowerCase().includes(needle) ||
        inv.goal.toLowerCase().includes(needle) ||
        inv.source_label.toLowerCase().includes(needle)
      );
    });
  }, [investigations, query, statusFilter]);

  async function openCreate() {
    setCreateOpen(true);
    setCreateError(null);
    if (datasets === null) {
      try {
        const all = await api.listDatasets();
        const ready = all.filter((d) => d.status === "ready");
        setDatasets(ready);
        setSelectedSource(ready[0]?.id ?? "");
      } catch {
        setDatasets([]);
      }
    }
    if (models === null) {
      try {
        setModels(await api.listDataModels());
      } catch {
        setModels([]);
      }
    }
  }

  function switchSourceKind(kind: "dataset" | "data_model") {
    setSourceKind(kind);
    setSelectedSource(
      kind === "dataset" ? (datasets?.[0]?.id ?? "") : (models?.[0]?.id ?? ""),
    );
  }

  async function create() {
    if (!goal.trim() || !selectedSource || creating) return;
    setCreating(true);
    setCreateError(null);
    try {
      const created = await api.createInvestigation({
        title: title.trim() || goal.trim().slice(0, 80),
        goal: goal.trim(),
        dataset_id: sourceKind === "dataset" ? selectedSource : null,
        data_model_id: sourceKind === "data_model" ? selectedSource : null,
      });
      router.push(`/analyst/${created.id}`);
    } catch (err) {
      setCreateError(
        err instanceof ApiError
          ? err.friendlyMessage
          : "The investigation couldn't be created. Please try again.",
      );
      setCreating(false);
    }
  }

  async function cancel(investigation: AnalystInvestigationSummary) {
    if (cancellingId) return;
    setCancellingId(investigation.id);
    try {
      await api.cancelInvestigation(investigation.id);
      setInvestigations(
        (list) =>
          list?.map((item) =>
            item.id === investigation.id ? { ...item, status: "cancelled" } : item,
          ) ?? null,
      );
    } catch {
      setError("The investigation couldn't be cancelled. Please try again.");
    } finally {
      setCancellingId(null);
    }
  }

  const sources =
    sourceKind === "dataset"
      ? (datasets ?? []).map((d) => ({ id: d.id, name: d.name }))
      : (models ?? []).map((m) => ({ id: m.id, name: m.name }));

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Analysis"
        title="AI Analyst"
        description="Give Souly a broad objective. It proposes a bounded investigation plan, you approve it, and every step runs through the verified analysis pipeline."
        actions={
          <Button onClick={() => void openCreate()}>
            <Plus aria-hidden />
            New investigation
          </Button>
        }
      />

      {error ? (
        <ErrorState
          className="mt-8"
          title="Investigations couldn't be loaded"
          description={error}
          onRetry={() => setReloadToken((token) => token + 1)}
        />
      ) : investigations === null ? (
        <LoadingState className="mt-8" label="Loading investigations" rows={4} />
      ) : investigations.length === 0 ? (
        <EmptyState
          className="mt-8"
          icon={<SearchCheck aria-hidden />}
          title="No investigations yet"
          description="Ask something broad like “Analyze our Q3 sales performance” or “Find the main factors affecting revenue”, and Souly will plan a bounded investigation for your approval."
          action={
            <Button variant="outline" onClick={() => void openCreate()}>
              <Plus aria-hidden />
              Start an investigation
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
              placeholder="Search investigations…"
              aria-label="Search investigations"
            />
            <Select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
              wrapperClassName="sm:max-w-48"
            >
              <option value="all">All statuses</option>
              {[
                "draft",
                "planning",
                "awaiting_approval",
                "running",
                "paused",
                "waiting_for_clarification",
                "completed",
                "failed",
                "cancelled",
              ].map((status) => (
                <option key={status} value={status}>
                  {status.charAt(0).toUpperCase() + status.slice(1).replaceAll("_", " ")}
                </option>
              ))}
            </Select>
            <p className="text-xs text-subtle-foreground sm:ml-auto" aria-live="polite">
              {visible.length} of {investigations.length}
            </p>
          </div>

          {visible.length === 0 ? (
            <EmptyState
              className="mt-8"
              icon={<SearchCheck aria-hidden />}
              title="Nothing matches these filters"
              description="Try another search term, or reset the status filter."
              action={
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setQuery("");
                    setStatusFilter("all");
                  }}
                >
                  Clear filters
                </Button>
              }
            />
          ) : (
            <ul className="mt-6 space-y-3">
              {visible.map((inv) => {
                const done = inv.step_count > 0 ? inv.completed_steps / inv.step_count : 0;
                const cancellable = !["completed", "failed", "cancelled"].includes(inv.status);
                return (
                  <li key={inv.id} className="group">
                    <div className="rounded-panel border border-border bg-surface p-4 shadow-panel transition-colors hover:border-border-strong sm:p-5">
                      <div className="flex items-start justify-between gap-3">
                        <Link href={`/analyst/${inv.id}`} className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <h2 className="truncate text-[13px] font-semibold tracking-[-0.01em] group-hover:text-accent">
                              {inv.title || inv.goal}
                            </h2>
                            <Badge variant={statusBadgeVariant(inv.status)}>
                              {statusLabel(inv.status)}
                            </Badge>
                          </div>
                          <p className="mt-1 line-clamp-2 text-xs leading-5 text-muted-foreground">
                            {inv.goal}
                          </p>
                        </Link>
                        <div className="flex shrink-0 items-center gap-1">
                          <Link
                            href={`/analyst/${inv.id}`}
                            aria-label={`Open ${inv.title || "investigation"}`}
                            className="rounded p-1.5 text-subtle-foreground transition-colors hover:bg-surface-muted hover:text-foreground"
                          >
                            <ArrowUpRight className="size-3.5" aria-hidden />
                          </Link>
                          {cancellable ? (
                            <button
                              type="button"
                              aria-label={`Cancel ${inv.title || "investigation"}`}
                              onClick={() => void cancel(inv)}
                              disabled={cancellingId === inv.id}
                              className="rounded p-1.5 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-destructive focus-visible:opacity-100 disabled:opacity-50 group-hover:opacity-100"
                            >
                              {cancellingId === inv.id ? (
                                <Loader2 className="size-3.5 animate-spin" aria-hidden />
                              ) : (
                                <Square className="size-3.5" aria-hidden />
                              )}
                            </button>
                          ) : null}
                        </div>
                      </div>

                      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-[11px] text-subtle-foreground">
                        <span className="truncate font-mono">{inv.source_label}</span>
                        <span>
                          {inv.completed_steps}/{inv.step_count} steps completed
                        </span>
                        <span>
                          {inv.finding_count} finding{inv.finding_count === 1 ? "" : "s"}
                        </span>
                        <span>Updated {formatRelativeDate(inv.updated_at)}</span>
                      </div>
                      <Progress
                        value={done * 100}
                        label={`${inv.completed_steps} of ${inv.step_count} steps complete`}
                        className="mt-3"
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New investigation"
        description="Souly plans first. Nothing runs until you review and approve the plan."
        footer={
          <>
            <Button variant="ghost" size="sm" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              onClick={() => void create()}
              disabled={creating || !goal.trim() || !selectedSource}
            >
              {creating ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
              Create investigation
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="inv-goal" className="text-xs font-medium text-foreground">
              What should I investigate?
            </label>
            <textarea
              id="inv-goal"
              value={goal}
              onChange={(event) => setGoal(event.target.value)}
              rows={3}
              placeholder="e.g. Analyze why September revenue declined and where the biggest gaps are."
              className="w-full resize-none rounded-control border border-border bg-surface px-3 py-2 text-[13px] leading-5 text-foreground shadow-xs placeholder:text-subtle-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
            />
          </div>
          <div className="space-y-1.5">
            <label htmlFor="inv-title" className="text-xs font-medium text-foreground">
              Title <span className="text-subtle-foreground">(optional)</span>
            </label>
            <Input
              id="inv-title"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="Q3 revenue investigation"
            />
          </div>
          <div className="space-y-1.5">
            <span className="text-xs font-medium text-foreground">Data source</span>
            <div className="flex gap-1.5">
              <Button
                size="sm"
                variant={sourceKind === "dataset" ? "default" : "outline"}
                onClick={() => switchSourceKind("dataset")}
              >
                Dataset
              </Button>
              <Button
                size="sm"
                variant={sourceKind === "data_model" ? "default" : "outline"}
                onClick={() => switchSourceKind("data_model")}
              >
                Data model
              </Button>
            </div>
            <Select
              aria-label="Data source"
              value={selectedSource}
              onChange={(event) => setSelectedSource(event.target.value)}
            >
              <option value="" disabled>
                {sourceKind === "dataset"
                  ? datasets === null
                    ? "Loading datasets…"
                    : "Select a dataset"
                  : models === null
                    ? "Loading data models…"
                    : "Select a data model"}
              </option>
              {sources.map((source) => (
                <option key={source.id} value={source.id}>
                  {source.name}
                </option>
              ))}
            </Select>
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
