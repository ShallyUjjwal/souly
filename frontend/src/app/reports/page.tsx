"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FileText, Loader2, Plus, Trash2 } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { DataModelSummary, Dataset, ReportSummary } from "@/lib/types";
import { formatDate, formatRelativeDate } from "@/lib/format";
import { PageHeader } from "@/components/ui/page-header";
import { SearchInput } from "@/components/ui/search-input";
import { Select } from "@/components/ui/select";
import { Modal } from "@/components/ui/overlays";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ConfirmDialog } from "@/components/reports/report-components";

type SortKey = "recent" | "name" | "blocks";

const SORT_LABELS: Record<SortKey, string> = {
  recent: "Recently updated",
  name: "Name (A–Z)",
  blocks: "Most blocks",
};

export default function ReportsPage() {
  const router = useRouter();
  const [reports, setReports] = React.useState<ReportSummary[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadToken, setReloadToken] = React.useState(0);
  const [query, setQuery] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState("all");
  const [sort, setSort] = React.useState<SortKey>("recent");

  const [createOpen, setCreateOpen] = React.useState(false);
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [models, setModels] = React.useState<DataModelSummary[] | null>(null);
  const [sourceKind, setSourceKind] = React.useState<"dataset" | "data_model">("dataset");
  const [selectedSource, setSelectedSource] = React.useState("");
  const [name, setName] = React.useState("");
  const [creating, setCreating] = React.useState(false);
  const [createError, setCreateError] = React.useState<string | null>(null);
  const [deletingId, setDeletingId] = React.useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = React.useState<ReportSummary | null>(null);

  React.useEffect(() => {
    let alive = true;
    setReports(null);
    api
      .listReports()
      .then((list) => alive && setReports(list))
      .catch(() => alive && setError("We couldn't load your reports. Please try again."));
    return () => {
      alive = false;
    };
  }, [reloadToken]);

  const statuses = React.useMemo(
    () => [...new Set((reports ?? []).map((report) => report.status))],
    [reports],
  );

  const visible = React.useMemo(() => {
    const needle = query.trim().toLowerCase();
    const list = (reports ?? []).filter((report) => {
      if (statusFilter !== "all" && report.status !== statusFilter) return false;
      if (!needle) return true;
      return (
        report.name.toLowerCase().includes(needle) ||
        (report.description ?? "").toLowerCase().includes(needle) ||
        report.source_label.toLowerCase().includes(needle)
      );
    });
    return [...list].sort((a, b) => {
      if (sort === "name") return a.name.localeCompare(b.name);
      if (sort === "blocks") return b.block_count - a.block_count;
      return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime();
    });
  }, [reports, query, statusFilter, sort]);

  async function openCreate() {
    setCreateOpen(true);
    setCreateError(null);
    if (datasets === null) {
      try {
        const all = await api.listDatasets();
        const ready = all.filter((dataset) => dataset.status === "ready");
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

  async function handleCreate() {
    if (!selectedSource || creating) return;
    setCreating(true);
    setCreateError(null);
    try {
      const created = await api.createReport({
        name: name.trim() || "Untitled report",
        dataset_id: sourceKind === "dataset" ? selectedSource : null,
        data_model_id: sourceKind === "data_model" ? selectedSource : null,
      });
      router.push(`/reports/${created.id}`);
    } catch (e) {
      setCreateError(
        e instanceof ApiError ? e.friendlyMessage : "The report couldn't be created.",
      );
      setCreating(false);
    }
  }

  async function handleDelete(report: ReportSummary) {
    if (deletingId) return;
    setConfirmDelete(null);
    setDeletingId(report.id);
    try {
      await api.deleteReport(report.id);
      setReports((prev) => prev?.filter((r) => r.id !== report.id) ?? null);
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The report couldn't be deleted.");
    } finally {
      setDeletingId(null);
    }
  }

  const sources =
    sourceKind === "dataset"
      ? (datasets ?? []).map((dataset) => ({ id: dataset.id, name: dataset.name }))
      : (models ?? []).map((model) => ({ id: model.id, name: model.name }));

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Deliverables"
        title="Reports"
        description="Document-style business reports composed from verified analyses — every number traceable to its evidence."
        actions={
          <Button onClick={() => void openCreate()}>
            <Plus aria-hidden />
            New report
          </Button>
        }
      />

      {error ? (
        <ErrorState
          className="mt-8"
          title="Reports couldn't be loaded"
          description={error}
          onRetry={() => setReloadToken((token) => token + 1)}
        />
      ) : reports === null ? (
        <LoadingState className="mt-8" label="Loading reports" rows={4} />
      ) : reports.length === 0 ? (
        <EmptyState
          className="mt-8"
          icon={<FileText aria-hidden />}
          title="No reports yet"
          description="Create a report to compose verified analyses into a shareable business document with sections, KPI blocks and exports."
          action={
            <Button variant="outline" onClick={() => void openCreate()}>
              <Plus aria-hidden />
              New report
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
              placeholder="Search reports…"
              aria-label="Search reports"
            />
            <div className="flex items-center gap-2">
              <Select
                aria-label="Filter by status"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
                wrapperClassName="min-w-32"
              >
                <option value="all">All statuses</option>
                {statuses.map((status) => (
                  <option key={status} value={status}>
                    {status.charAt(0).toUpperCase() + status.slice(1)}
                  </option>
                ))}
              </Select>
              <Select
                aria-label="Sort reports"
                value={sort}
                onChange={(event) => setSort(event.target.value as SortKey)}
                wrapperClassName="min-w-40"
              >
                {(Object.keys(SORT_LABELS) as SortKey[]).map((key) => (
                  <option key={key} value={key}>
                    {SORT_LABELS[key]}
                  </option>
                ))}
              </Select>
            </div>
            <p className="text-xs text-subtle-foreground sm:ml-auto" aria-live="polite">
              {visible.length} of {reports.length}
            </p>
          </div>

          {visible.length === 0 ? (
            <EmptyState
              className="mt-8"
              icon={<FileText aria-hidden />}
              title="No reports match these filters"
              description="Try another search term, or reset the filters to see every report."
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
            <ul className="mt-6 divide-y divide-border/70 overflow-hidden rounded-panel border border-border bg-surface shadow-panel">
              {visible.map((report) => (
                <li
                  key={report.id}
                  className="group flex items-center gap-3 px-4 py-3.5 transition-colors hover:bg-surface-muted/40 sm:px-5"
                >
                  <span className="hidden size-8 shrink-0 items-center justify-center rounded-lg border border-border bg-surface-raised text-subtle-foreground sm:flex">
                    <FileText className="size-3.5" aria-hidden />
                  </span>
                  <Link href={`/reports/${report.id}`} className="min-w-0 flex-1 rounded-sm">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-[13px] font-medium group-hover:text-accent">
                        {report.name}
                      </span>
                      <Badge variant={report.status === "draft" ? "default" : "accent"}>
                        {report.status}
                      </Badge>
                    </span>
                    <span className="mt-0.5 block truncate text-xs text-muted-foreground">
                      {report.description ?? "No description"}
                    </span>
                  </Link>
                  <dl className="hidden shrink-0 items-center gap-6 text-xs text-muted-foreground lg:flex">
                    <div className="w-32 truncate text-right">
                      <dt className="text-[11px] text-subtle-foreground">Source</dt>
                      <dd className="truncate">{report.source_label}</dd>
                    </div>
                    <div className="text-right">
                      <dt className="text-[11px] text-subtle-foreground">Structure</dt>
                      <dd className="tabular-nums">
                        {report.section_count} sections · {report.block_count} blocks
                      </dd>
                    </div>
                    <div className="w-24 text-right">
                      <dt className="text-[11px] text-subtle-foreground">Created</dt>
                      <dd className="tabular-nums" title={formatRelativeDate(report.created_at)}>
                        {formatDate(report.created_at)}
                      </dd>
                    </div>
                  </dl>
                  <button
                    type="button"
                    aria-label={`Delete report ${report.name}`}
                    onClick={() => setConfirmDelete(report)}
                    disabled={deletingId === report.id}
                    className="rounded p-1.5 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-destructive focus-visible:opacity-100 disabled:opacity-50 group-hover:opacity-100"
                  >
                    {deletingId === report.id ? (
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

      <ConfirmDialog
        open={confirmDelete !== null}
        title="Delete report?"
        message={
          <>
            &ldquo;{confirmDelete?.name}&rdquo; and its sections, text and layout will be permanently
            deleted. Datasets and analyses are not deleted.
          </>
        }
        confirmLabel="Delete report"
        busy={deletingId !== null}
        onConfirm={() => confirmDelete && void handleDelete(confirmDelete)}
        onCancel={() => setConfirmDelete(null)}
      />

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New report"
        description="A report is built from one dataset or data model."
        footer={
          <>
            <Button variant="ghost" size="sm" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              onClick={() => void handleCreate()}
              disabled={creating || !selectedSource}
            >
              {creating ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
              Create report
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="report-name" className="text-xs font-medium text-foreground">
              Report name
            </label>
            <Input
              id="report-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="e.g. Quarterly Business Review"
            />
          </div>
          <div className="space-y-1.5">
            <span className="text-xs font-medium text-foreground">Source</span>
            <div
              role="radiogroup"
              aria-label="Report source kind"
              className="flex gap-1.5"
            >
              <Button
                size="sm"
                variant={sourceKind === "dataset" ? "default" : "outline"}
                role="radio"
                aria-checked={sourceKind === "dataset"}
                onClick={() => switchSourceKind("dataset")}
              >
                Dataset
              </Button>
              <Button
                size="sm"
                variant={sourceKind === "data_model" ? "default" : "outline"}
                role="radio"
                aria-checked={sourceKind === "data_model"}
                onClick={() => switchSourceKind("data_model")}
              >
                Data model
              </Button>
            </div>
          </div>
          <div className="space-y-1.5">
            <label htmlFor="report-source" className="text-xs font-medium text-foreground">
              {sourceKind === "dataset" ? "Dataset" : "Data model"}
            </label>
            {sources.length === 0 ? (
              <p className="text-xs leading-5 text-muted-foreground">
                {sourceKind === "dataset"
                  ? "No ready datasets — upload one first on the "
                  : "No data models yet — create one on the "}
                <Link
                  href={sourceKind === "dataset" ? "/datasets" : "/models"}
                  className="underline"
                >
                  {sourceKind === "dataset" ? "datasets page" : "data models page"}
                </Link>
                .
              </p>
            ) : (
              <Select
                id="report-source"
                value={selectedSource}
                onChange={(event) => setSelectedSource(event.target.value)}
              >
                {sources.map((source) => (
                  <option key={source.id} value={source.id}>
                    {source.name}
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
