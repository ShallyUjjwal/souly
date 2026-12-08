"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowRight,
  BarChart3,
  Compass,
  FileText,
  History,
  Layers3,
  Loader2,
  Network,
  Pencil,
  SlidersHorizontal,
  Trash2,
} from "lucide-react";

import { api, ApiError, getCachedAnalysis, getCachedAnalysisEntries } from "@/lib/api";
import type {
  CachedAnalysis,
  DatasetDetail,
  DatasetProfileResponse,
  DatasetSchemaResponse,
} from "@/lib/types";
import {
  countLabel,
  formatDate,
  formatHealthPercent,
  formatInteger,
} from "@/lib/format";
import {
  ColumnList,
  DatasetHealthCard,
  DatasetStatusBadge,
} from "@/components/datasets/dataset-components";
import { AnomalyPanel } from "@/components/datasets/anomaly-panel";
import { SemanticReview } from "@/components/datasets/semantic-review";
import { DatasetDashboard } from "@/components/datasets/dataset-dashboard";
import { DatasetTable } from "@/components/datasets/dataset-table";
import { QuestionInput } from "@/components/analyst/question-input";
import { PageHeader, SectionHeader } from "@/components/ui/page-header";
import { Tabs } from "@/components/ui/tabs";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/overlays";
import { StatusBadge } from "@/components/ui/status-badge";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState, Alert } from "@/components/ui/feedback";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "dashboard", label: "Dashboard" },
  { id: "table", label: "Table" },
  { id: "schema", label: "Schema" },
  { id: "profile", label: "Profile" },
  { id: "explore", label: "Explore" },
  { id: "model", label: "Model" },
];

function humanize(value: string): string {
  const spaced = value.replaceAll("_", " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export default function DatasetDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [dataset, setDataset] = React.useState<DatasetDetail | null>(null);
  const [profile, setProfile] = React.useState<DatasetProfileResponse | null>(null);
  const [profileLoading, setProfileLoading] = React.useState(true);
  const [schema, setSchema] = React.useState<DatasetSchemaResponse | null>(null);
  const [schemaLoading, setSchemaLoading] = React.useState(false);
  const [schemaError, setSchemaError] = React.useState<string | null>(null);
  const [notFound, setNotFound] = React.useState(false);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [reloadToken, setReloadToken] = React.useState(0);
  const [tab, setTab] = React.useState("overview");
  const [question, setQuestion] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [askError, setAskError] = React.useState<string | null>(null);
  const [deleting, setDeleting] = React.useState(false);
  const [renameOpen, setRenameOpen] = React.useState(false);
  const [renameValue, setRenameValue] = React.useState("");
  const [renaming, setRenaming] = React.useState(false);
  const [renameError, setRenameError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    setDataset(null);
    setProfile(null);
    setProfileLoading(true);
    setSchema(null);
    setTab("overview");
    setNotFound(false);
    setLoadError(null);
    api
      .getDataset(params.id)
      .then(async (ds) => {
        if (!alive) return;
        setDataset(ds);
        const p = await api
          .getDatasetProfile(ds.id)
          .catch(() => null)
          .finally(() => {
            if (alive) setProfileLoading(false);
          });
        if (!alive) return;
        setProfile(p);
      })
      .catch((e) => {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 404) setNotFound(true);
        else
          setLoadError(
            e instanceof ApiError
              ? e.friendlyMessage
              : "Something went wrong loading this dataset.",
          );
      });
    return () => {
      alive = false;
    };
  }, [params.id, reloadToken]);

  React.useEffect(() => {
    if (tab !== "schema" || !dataset || schema) return;
    let alive = true;
    setSchemaLoading(true);
    setSchemaError(null);
    api
      .getDatasetSchema(dataset.id)
      .then((response) => {
        if (alive) setSchema(response);
      })
      .catch((caught) => {
        if (alive) {
          setSchemaError(
            caught instanceof ApiError
              ? caught.friendlyMessage
              : "The schema could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (alive) setSchemaLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [dataset, schema, tab]);

  const history = React.useMemo<CachedAnalysis[]>(() => {
    if (!dataset) return [];
    return getCachedAnalysisEntries()
      .map((entry) => getCachedAnalysis(entry.analysis_id))
      .filter((entry): entry is CachedAnalysis =>
        Boolean(entry && entry.dataset_id === dataset.id),
      )
      .reverse();
  }, [dataset]);

  async function handleSubmit(q: string) {
    if (!dataset) return;
    setSubmitting(true);
    setAskError(null);
    try {
      const analysis = await api.queryAnalysis(dataset.id, q);
      router.push(`/analysis/${analysis.analysis_id}`);
    } catch (e) {
      setAskError(
        e instanceof ApiError ? e.friendlyMessage : "Something went wrong. Please try again.",
      );
      setSubmitting(false);
    }
  }

  function openRename() {
    if (!dataset) return;
    setRenameValue(dataset.name);
    setRenameError(null);
    setRenameOpen(true);
  }

  async function handleRename(event: React.FormEvent) {
    event.preventDefault();
    if (!dataset || renaming) return;
    const name = renameValue.trim();
    if (!name) {
      setRenameError("Enter a dataset name.");
      return;
    }
    setRenaming(true);
    setRenameError(null);
    try {
      const updated = await api.renameDataset(dataset.id, name);
      setDataset(updated);
      setRenameOpen(false);
    } catch (e) {
      setRenameError(
        e instanceof ApiError ? e.friendlyMessage : "The dataset couldn't be renamed.",
      );
    } finally {
      setRenaming(false);
    }
  }

  async function handleDelete() {
    if (!dataset || deleting) return;
    setDeleting(true);
    try {
      await api.deleteDataset(dataset.id);
      router.push("/datasets");
    } catch (e) {
      setDeleting(false);
      setLoadError(
        e instanceof ApiError ? e.friendlyMessage : "The dataset couldn't be deleted.",
      );
    }
  }

  if (notFound) {
    return (
      <div className="mx-auto w-full max-w-3xl px-5 py-16 sm:px-6 lg:px-10">
        <EmptyState
          title="Dataset not found"
          description="This dataset may have been deleted."
          action={<Button onClick={() => router.push("/datasets")}>Back to datasets</Button>}
        />
      </div>
    );
  }

  if (loadError && !dataset) {
    return (
      <div className="mx-auto w-full max-w-3xl px-5 py-16 sm:px-6 lg:px-10">
        <ErrorState
          title="Something went wrong"
          description={loadError}
          onRetry={() => setReloadToken((token) => token + 1)}
        />
        <Button
          variant="outline"
          className="mt-4"
          onClick={() => router.push("/datasets")}
        >
          Back to datasets
        </Button>
      </div>
    );
  }

  if (!dataset) {
    return (
      <div
        className="mx-auto w-full max-w-6xl space-y-4 px-5 py-10 sm:px-6 lg:px-10"
        aria-busy="true"
      >
        <Skeleton className="h-3 w-24" />
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-4 w-80" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }

  const askable = dataset.status === "ready";
  const data = profile?.profile;

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        breadcrumb={[
          { label: "Datasets", href: "/datasets" },
          { label: dataset.name },
        ]}
        eyebrow={
          <span className="flex items-center gap-2">
            Dataset
            <DatasetStatusBadge status={dataset.status} />
          </span>
        }
        title={dataset.name}
        description={
          <span className="tabular-nums">
            {countLabel(dataset.row_count, "row")} ·{" "}
            {countLabel(dataset.column_count, "column")} ·{" "}
            <span className="font-mono text-xs">{dataset.original_filename}</span>
          </span>
        }
        actions={
          <div className="flex items-center gap-1">
            <Button variant="ghost" size="sm" onClick={openRename}>
              <Pencil className="size-3.5" aria-hidden />
              Rename
            </Button>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                if (window.confirm(`Delete “${dataset.name}”? Its data table will be removed.`)) {
                  void handleDelete();
                }
              }}
              disabled={deleting}
              className="text-destructive hover:text-destructive"
            >
              {deleting ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden />
              ) : (
                <Trash2 className="size-3.5" aria-hidden />
              )}
              Delete dataset
            </Button>
          </div>
        }
      />

      <Modal
        open={renameOpen}
        onClose={() => {
          if (!renaming) setRenameOpen(false);
        }}
        title="Rename dataset"
        description="This changes the display name only. The original file and data stay exactly the same."
        size="sm"
        footer={
          <>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setRenameOpen(false)}
              disabled={renaming}
            >
              Cancel
            </Button>
            <Button
              size="sm"
              type="submit"
              form="rename-dataset-form"
              loading={renaming}
              disabled={!renameValue.trim()}
            >
              Save name
            </Button>
          </>
        }
      >
        <form id="rename-dataset-form" onSubmit={handleRename}>
          <label htmlFor="dataset-name" className="text-xs font-medium text-muted-foreground">
            Dataset name
          </label>
          <Input
            id="dataset-name"
            value={renameValue}
            maxLength={255}
            autoFocus
            onChange={(event) => setRenameValue(event.target.value)}
            className="mt-1.5"
            aria-invalid={renameError ? true : undefined}
            aria-describedby={renameError ? "dataset-name-error" : undefined}
          />
          {renameError ? (
            <p id="dataset-name-error" role="alert" className="mt-2 text-xs text-destructive">
              {renameError}
            </p>
          ) : null}
        </form>
      </Modal>

      {loadError ? (
        <ErrorState className="mt-6" title="Action failed" description={loadError} />
      ) : null}

      {askable ? (
        <Card className="mt-6 flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-lg border border-border bg-surface-raised text-accent">
              <SlidersHorizontal className="size-4" aria-hidden />
            </span>
            <div>
              <p className="text-[13px] font-medium">Schema &amp; column types</p>
              <p className="mt-0.5 text-xs leading-5 text-muted-foreground">
                Review the detected types, inspect sample values, and set the final schema used by
                every question and report.
              </p>
            </div>
          </div>
          <Link href={`/datasets/${dataset.id}/schema`} className="shrink-0">
            <Button variant="outline" size="sm">
              <SlidersHorizontal className="size-3.5" aria-hidden />
              Review schema
            </Button>
          </Link>
        </Card>
      ) : null}

      {/* Ask */}
      <div className="mt-6">
        {askable ? (
          <>
            <QuestionInput
              id="dataset-question"
              value={question}
              onValueChange={setQuestion}
              placeholder={`Ask about ${dataset.name}…`}
              onSubmit={handleSubmit}
              loading={submitting}
            />
            {askError ? (
              <p role="alert" className="mt-2 text-xs text-destructive">
                {askError}
              </p>
            ) : null}
          </>
        ) : (
          <Alert tone={dataset.status === "processing" ? "warning" : "error"}>
            {dataset.status === "processing"
              ? "This dataset is still being processed. Profiling and analysis will become available shortly."
              : "This dataset failed to ingest, so it can't be analyzed. Try re-uploading the file."}
          </Alert>
        )}
      </div>

      <div className="mt-6 overflow-x-auto">
        <Tabs items={TABS} value={tab} onValueChange={setTab} aria-label="Dataset sections" />
      </div>

      <div className="mt-6 animate-enter" key={tab}>
        {tab === "overview" ? (
          <div className="grid gap-6 lg:grid-cols-3">
            <div className="space-y-6 lg:col-span-2">
              {data ? (
                <DatasetHealthCard profile={data} />
              ) : profileLoading ? (
                <Skeleton className="h-36 w-full" />
              ) : (
                <EmptyState
                  compact
                  title="No profile available"
                  description="Profiling hasn't produced a report for this dataset yet. Metadata and preview remain accurate."
                />
              )}
              <Card>
                <div className="px-5 pb-2 pt-5">
                  <h2 className="text-card font-semibold">Dataset metadata</h2>
                </div>
                <dl className="grid grid-cols-2 gap-x-6 gap-y-4 px-5 pb-5 sm:grid-cols-3">
                  {[
                    { label: "File", value: dataset.original_filename },
                    { label: "Source", value: humanize(dataset.source_type) },
                    { label: "Rows", value: formatInteger(dataset.row_count) },
                    { label: "Columns", value: formatInteger(dataset.column_count) },
                    { label: "Uploaded", value: formatDate(dataset.created_at) },
                    { label: "Last updated", value: formatDate(dataset.updated_at) },
                  ].map((item) => (
                    <div key={item.label} className="min-w-0">
                      <dt className="text-[11px] uppercase tracking-[0.08em] text-subtle-foreground">
                        {item.label}
                      </dt>
                      <dd className="mt-1 truncate text-[13px] tabular-nums text-foreground">
                        {item.value}
                      </dd>
                    </div>
                  ))}
                </dl>
              </Card>
            </div>
            <div>
              <ColumnList profile={data} columns={dataset.columns} />
            </div>
          </div>
        ) : null}

        {tab === "dashboard" ? <DatasetDashboard datasetId={dataset.id} datasetName={dataset.name} /> : null}

        {tab === "table" ? (
          <DatasetTable
            datasetId={dataset.id}
            columns={dataset.columns}
          />
        ) : null}

        {tab === "schema" ? (
          <section aria-label="Schema" className="space-y-4">
            <SectionHeader
              title="Schema"
              description="Detected, AI-suggested and user-approved types stay separate. The saved final schema is what every analysis uses."
              action={
                <Link href={`/datasets/${dataset.id}/schema`}>
                  <Button size="sm">
                    <SlidersHorizontal className="size-3.5" aria-hidden /> Open schema editor
                  </Button>
                </Link>
              }
            />
            {schemaLoading && !schema ? (
              <Skeleton className="h-64 w-full" />
            ) : schemaError ? (
              <ErrorState description={schemaError} />
            ) : schema ? (
              <>
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                  <StatusBadge status={schema.schema_status === "reviewed" ? "verified" : "pending"} label={humanize(schema.schema_status)} />
                  <span>Version {schema.schema_version}</span>
                  <span aria-hidden>·</span>
                  <span>{schema.columns.filter((column) => !column.excluded).length} included columns</span>
                  {schema.raw_available ? <span className="text-success">Original values retained</span> : null}
                </div>
                <div className="overflow-hidden rounded-panel border border-border bg-surface shadow-panel">
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-xs">
                      <caption className="sr-only">Final schema and validation flags</caption>
                      <thead>
                        <tr className="border-b border-border bg-surface-muted/60 text-left">
                          {["Column", "Detected", "AI suggestion", "Final type", "Nullable", "Key", "Unique", "Status"].map((heading) => (
                            <th key={heading} scope="col" className="whitespace-nowrap px-3 py-2 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">
                              {heading}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {schema.columns.map((column) => (
                          <tr key={column.id} className="border-b border-border/60 last:border-0">
                            <th scope="row" className="whitespace-nowrap px-3 py-2 text-left font-mono font-medium">{column.name}</th>
                            <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">{column.detected_type}</td>
                            <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">{column.ai_type ?? "—"}</td>
                            <td className="whitespace-nowrap px-3 py-2 font-medium">{column.final_type}</td>
                            <td className="px-3 py-2 text-muted-foreground">{column.nullable ? "Yes" : "No"}</td>
                            <td className="px-3 py-2">{column.is_primary_key ? "PK" : "—"}</td>
                            <td className="px-3 py-2">{column.is_unique ? "Yes" : "—"}</td>
                            <td className="px-3 py-2 text-muted-foreground">{column.excluded ? "Excluded" : column.invalid_count > 0 ? `${column.invalid_count} invalid` : "Included"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </>
            ) : null}
            <div className="pt-4">
              <SemanticReview datasetId={dataset.id} />
            </div>
          </section>
        ) : null}

        {tab === "explore" ? (
          <section aria-label="Explore" className="space-y-4">
            <SectionHeader
              title="Explore this dataset"
              description="Build a visual query from the measured fields. Every view runs through validation and the read-only executor."
            />
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
              <Card className="p-5">
                <div className="flex items-start gap-3">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-accent-muted text-accent-muted-foreground">
                    <Compass className="size-4" aria-hidden />
                  </span>
                  <div>
                    <h3 className="text-card font-semibold">Interactive exploration</h3>
                    <p className="mt-1 max-w-lg text-xs leading-5 text-muted-foreground">
                      Pick dimensions and measures, change chart types, apply filters and inspect the exact SQL behind every chart. Save useful views to a dashboard.
                    </p>
                  </div>
                </div>
                <div className="mt-5 grid gap-3 sm:grid-cols-2">
                  <div className="rounded-control border border-border bg-surface-muted/40 p-3">
                    <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-subtle-foreground">Dimensions</p>
                    <p className="mt-1 text-xl font-semibold tabular-nums">{data?.dataset.likely_dimensions.length ?? "—"}</p>
                    <p className="mt-1 truncate text-[11px] text-muted-foreground">{data?.dataset.likely_dimensions.slice(0, 4).join(", ") || "Available after profiling"}</p>
                  </div>
                  <div className="rounded-control border border-border bg-surface-muted/40 p-3">
                    <p className="text-[10px] font-semibold uppercase tracking-[0.08em] text-subtle-foreground">Measures</p>
                    <p className="mt-1 text-xl font-semibold tabular-nums">{data?.dataset.likely_measures.length ?? "—"}</p>
                    <p className="mt-1 truncate text-[11px] text-muted-foreground">{data?.dataset.likely_measures.slice(0, 4).join(", ") || "Available after profiling"}</p>
                  </div>
                </div>
                <Link href={`/explore?dataset=${dataset.id}`} className="mt-5 inline-flex">
                  <Button>
                    <BarChart3 className="size-3.5" aria-hidden /> Open Explore <ArrowRight className="size-3.5" aria-hidden />
                  </Button>
                </Link>
              </Card>
              <Card className="p-5">
                <Layers3 className="size-4 text-subtle-foreground" aria-hidden />
                <h3 className="mt-3 text-card font-semibold">Field groups</h3>
                <dl className="mt-3 space-y-2 text-xs">
                  <div className="flex items-center justify-between gap-2"><dt className="text-muted-foreground">Dates</dt><dd className="tabular-nums">{data?.dataset.date_columns ?? "—"}</dd></div>
                  <div className="flex items-center justify-between gap-2"><dt className="text-muted-foreground">Categories</dt><dd className="tabular-nums">{data?.dataset.categorical_columns ?? "—"}</dd></div>
                  <div className="flex items-center justify-between gap-2"><dt className="text-muted-foreground">Identifiers</dt><dd className="tabular-nums">{data?.dataset.likely_identifiers.length ?? "—"}</dd></div>
                  <div className="flex items-center justify-between gap-2"><dt className="text-muted-foreground">Missing values</dt><dd className="tabular-nums">{data ? formatInteger(data.quality.missing_values) : "—"}</dd></div>
                </dl>
              </Card>
            </div>
          </section>
        ) : null}

        {tab === "model" ? (
          <section aria-label="Semantic model">
            <SectionHeader
              title="Model"
              description="Use semantic roles and relationships to connect this dataset with others. Calculated metrics are only offered where the backend supports them."
            />
            <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
              <Card className="p-5">
                <div className="flex items-start gap-3">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-surface-muted text-subtle-foreground">
                    <Network className="size-4" aria-hidden />
                  </span>
                  <div>
                    <h3 className="text-card font-semibold">Semantic layer foundation</h3>
                    <p className="mt-1 max-w-xl text-xs leading-5 text-muted-foreground">
                      Souly already persists data models, table roles, relationships and derived datasets. Open Models to create a model across datasets or inspect existing joins.
                    </p>
                    <Link href="/models" className="mt-4 inline-flex">
                      <Button variant="outline" size="sm"><Network className="size-3.5" aria-hidden /> Open data models</Button>
                    </Link>
                  </div>
                </div>
              </Card>
              <Card className="p-5">
                <h3 className="text-card font-semibold">Detected semantics</h3>
                <dl className="mt-3 space-y-2 text-xs">
                  <div className="flex items-center justify-between gap-2"><dt className="text-muted-foreground">Measures</dt><dd className="tabular-nums">{data?.dataset.likely_measures.length ?? "—"}</dd></div>
                  <div className="flex items-center justify-between gap-2"><dt className="text-muted-foreground">Dimensions</dt><dd className="tabular-nums">{data?.dataset.likely_dimensions.length ?? "—"}</dd></div>
                  <div className="flex items-center justify-between gap-2"><dt className="text-muted-foreground">Identifiers</dt><dd className="tabular-nums">{data?.dataset.likely_identifiers.length ?? "—"}</dd></div>
                </dl>
                <p className="mt-3 border-t border-border pt-2 text-[11px] leading-4 text-subtle-foreground">
                  Numeric identifiers are not treated as measures. Relationships remain advisory until accepted.
                </p>
              </Card>
            </div>
          </section>
        ) : null}

        {tab === "profile" ? (
          <section aria-label="Columns and schema">
            <SectionHeader
              title="Column profile"
              description="Types and roles come from the profiler; null and unique counts are measured on the full table."
            />
            {data ? (
              <div className="mt-4 overflow-hidden rounded-panel border border-border bg-surface shadow-panel">
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-sm">
                    <caption className="sr-only">Dataset columns and profiling</caption>
                    <thead>
                      <tr className="border-b border-border bg-surface-muted/60 text-left">
                        {["Column", "Type", "Role", "Nulls", "Uniques", "Sample values"].map(
                          (heading) => (
                            <th
                              key={heading}
                              scope="col"
                              className="whitespace-nowrap px-4 py-2.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground"
                            >
                              {heading}
                            </th>
                          ),
                        )}
                      </tr>
                    </thead>
                    <tbody>
                      {data.column_profiles.map((column) => (
                        <tr
                          key={column.name}
                          className="border-b border-border/60 last:border-0"
                        >
                          <th
                            scope="row"
                            className="whitespace-nowrap px-4 py-2.5 text-left font-mono text-xs font-medium text-foreground"
                          >
                            {column.name}
                          </th>
                          <td className="whitespace-nowrap px-4 py-2.5 text-xs text-muted-foreground">
                            {column.type}
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 text-xs text-muted-foreground">
                            {humanize(column.role)}
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 text-xs tabular-nums text-muted-foreground">
                            {formatInteger(column.null_count)}
                            <span className="ml-1 text-subtle-foreground">
                              ({formatHealthPercent(column.null_percentage)})
                            </span>
                          </td>
                          <td className="whitespace-nowrap px-4 py-2.5 text-xs tabular-nums text-muted-foreground">
                            {formatInteger(column.unique_count)}
                          </td>
                          <td className="max-w-[22rem] truncate px-4 py-2.5 font-mono text-[11px] text-subtle-foreground">
                            {column.sample_values.slice(0, 4).join(", ") || "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : profileLoading ? (
              <Skeleton className="mt-4 h-64 w-full" />
            ) : (
              <div className="mt-4 overflow-hidden rounded-panel border border-border bg-surface">
                <ul className="divide-y divide-border/70">
                  {dataset.columns.map((column) => (
                    <li
                      key={column.name}
                      className="flex items-center justify-between gap-4 px-4 py-2.5"
                    >
                      <span className="font-mono text-xs">{column.name}</span>
                      <span className="text-xs text-muted-foreground">{column.type}</span>
                    </li>
                  ))}
                </ul>
                <p className="border-t border-border px-4 py-2.5 text-[11px] text-subtle-foreground">
                  Detailed column profiling isn&apos;t available for this dataset yet.
                </p>
              </div>
            )}
          </section>
        ) : null}

        {tab === "profile" ? (
          <section aria-label="Data quality" className="space-y-5">
            <SectionHeader
              title="Data quality"
              description="Measured observations plus a documented heuristic score. The score summarizes missing values, duplicates and column flags; it is not a business-correctness guarantee."
            />
            {data ? (
              <>
                <DatasetHealthCard profile={data} />
                <div className="grid gap-4 md:grid-cols-2">
                  {[
                    {
                      title: "High-null columns",
                      items: data.quality.high_null_columns,
                      empty: "No column is missing on a large share of rows.",
                    },
                    {
                      title: "Constant columns",
                      items: data.quality.constant_columns,
                      empty: "No column has a single repeated value.",
                    },
                    {
                      title: "High-cardinality columns",
                      items: data.quality.high_cardinality_columns,
                      empty: "No column has an unusually high number of distinct values.",
                    },
                    {
                      title: "Suspected mixed types",
                      items: data.quality.suspected_mixed_type_columns,
                      empty: "No column shows mixed value types.",
                    },
                  ].map((group) => (
                    <Card key={group.title} className="p-5">
                      <h3 className="text-card font-semibold">{group.title}</h3>
                      {group.items.length === 0 ? (
                        <p className="mt-1.5 text-xs leading-5 text-muted-foreground">
                          {group.empty}
                        </p>
                      ) : (
                        <ul className="mt-2 flex flex-wrap gap-1.5">
                          {group.items.map((item) => (
                            <li
                              key={item}
                              className="rounded border border-border bg-surface-muted px-2 py-0.5 font-mono text-[11px] text-foreground"
                            >
                              {item}
                            </li>
                          ))}
                        </ul>
                      )}
                    </Card>
                  ))}
                </div>
                <Card className="p-5">
                  <h3 className="text-card font-semibold">Measured totals</h3>
                  <dl className="mt-3 grid grid-cols-2 gap-4 sm:grid-cols-4">
                    <div>
                      <dt className="text-[11px] uppercase tracking-[0.08em] text-subtle-foreground">
                        Missing values
                      </dt>
                      <dd className="mt-1 text-lg font-semibold tabular-nums">
                        {formatInteger(data.quality.missing_values)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[11px] uppercase tracking-[0.08em] text-subtle-foreground">
                        Duplicate rows
                      </dt>
                      <dd className="mt-1 text-lg font-semibold tabular-nums">
                        {formatInteger(data.quality.duplicate_rows)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[11px] uppercase tracking-[0.08em] text-subtle-foreground">
                        Duplicate share
                      </dt>
                      <dd className="mt-1 text-lg font-semibold tabular-nums">
                        {formatHealthPercent(data.quality.duplicate_percentage)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[11px] uppercase tracking-[0.08em] text-subtle-foreground">
                        Profiled at
                      </dt>
                      <dd className="mt-1 text-[13px] font-medium">
                        {formatDate(data.generated_at)}
                      </dd>
                    </div>
                  </dl>
                </Card>
              </>
            ) : profileLoading ? (
              <Skeleton className="h-64 w-full" />
            ) : (
              <EmptyState
                title="No quality report yet"
                description="This dataset hasn't been profiled, so there is no quality data to show. Souly does not estimate it."
              />
            )}
          </section>
        ) : null}

        {tab === "profile" ? (
          <AnomalyPanel datasetId={dataset.id} profile={data ?? null} />
        ) : null}

        {tab === "profile" ? (
          <section aria-label="Profiling" className="space-y-5">
            <SectionHeader
              title="Profiling"
              description="The profiler's structural read of the dataset. All values are measured, not inferred."
            />
            {data ? (
              <>
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  {[
                    { label: "Numeric columns", value: data.dataset.numeric_columns },
                    { label: "Categorical columns", value: data.dataset.categorical_columns },
                    { label: "Date columns", value: data.dataset.date_columns },
                    { label: "Boolean columns", value: data.dataset.boolean_columns },
                  ].map((item) => (
                    <Card key={item.label} className="p-4">
                      <p className="text-[11px] uppercase tracking-[0.08em] text-subtle-foreground">
                        {item.label}
                      </p>
                      <p className="mt-1.5 text-2xl font-semibold tabular-nums">
                        {item.value}
                      </p>
                    </Card>
                  ))}
                </div>

                <div className="grid gap-4 md:grid-cols-2">
                  {[
                    { title: "Likely measures", items: data.dataset.likely_measures },
                    { title: "Likely dimensions", items: data.dataset.likely_dimensions },
                    { title: "Likely dates", items: data.dataset.likely_date_columns },
                    { title: "Likely identifiers", items: data.dataset.likely_identifiers },
                  ].map((group) => (
                    <Card key={group.title} className="p-5">
                      <h3 className="text-card font-semibold">{group.title}</h3>
                      {group.items.length === 0 ? (
                        <p className="mt-1.5 text-xs text-muted-foreground">
                          None detected for this dataset.
                        </p>
                      ) : (
                        <ul className="mt-2 flex flex-wrap gap-1.5">
                          {group.items.map((item) => (
                            <li
                              key={item}
                              className="rounded border border-border bg-surface-muted px-2 py-0.5 font-mono text-[11px]"
                            >
                              {item}
                            </li>
                          ))}
                        </ul>
                      )}
                    </Card>
                  ))}
                </div>

                {data.column_profiles.filter((column) => column.numeric_statistics).length > 0 ? (
                  <Card>
                    <div className="px-5 pb-3 pt-5">
                      <h3 className="text-card font-semibold">Numeric statistics</h3>
                      <p className="mt-1 text-xs text-muted-foreground">
                        Exact values as computed by the profiler.
                      </p>
                    </div>
                    <div className="overflow-x-auto border-t border-border">
                      <table className="w-full border-collapse text-sm">
                        <thead>
                          <tr className="border-b border-border bg-surface-muted/60 text-left">
                            {["Column", "Min", "Max", "Mean", "Median", "Std dev"].map(
                              (heading) => (
                                <th
                                  key={heading}
                                  scope="col"
                                  className="whitespace-nowrap px-4 py-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground"
                                >
                                  {heading}
                                </th>
                              ),
                            )}
                          </tr>
                        </thead>
                        <tbody>
                          {data.column_profiles
                            .filter((column) => column.numeric_statistics)
                            .map((column) => {
                              const stats = column.numeric_statistics!;
                              return (
                                <tr
                                  key={column.name}
                                  className="border-b border-border/60 last:border-0"
                                >
                                  <th
                                    scope="row"
                                    className="whitespace-nowrap px-4 py-2 text-left font-mono text-xs font-medium"
                                  >
                                    {column.name}
                                  </th>
                                  {[
                                    stats.min,
                                    stats.max,
                                    stats.mean,
                                    stats.median,
                                    stats.stddev,
                                  ].map((value, index) => (
                                    <td
                                      key={index}
                                      className="whitespace-nowrap px-4 py-2 text-xs tabular-nums text-muted-foreground"
                                    >
                                      {value ?? "—"}
                                    </td>
                                  ))}
                                </tr>
                              );
                            })}
                        </tbody>
                      </table>
                    </div>
                  </Card>
                ) : null}

                <p className="text-[11px] text-subtle-foreground">
                  Profile generated {formatDate(data.generated_at)}.
                </p>
              </>
            ) : profileLoading ? (
              <Skeleton className="h-72 w-full" />
            ) : (
              <EmptyState
                title="Not profiled yet"
                description="Profiling runs during ingestion. There is no profile to display for this dataset."
              />
            )}
          </section>
        ) : null}

        {tab === "overview" ? (
          <section aria-label="Analysis history" className="space-y-4">
            <SectionHeader
              title="Analysis history"
              description="Analyses run against this dataset from this browser session. Follow one to reopen its verified result."
            />
            {history.length === 0 ? (
              <EmptyState
                icon={<History aria-hidden />}
                title="No analyses in this session"
                description="Ask a question above to create the first verified analysis for this dataset."
              />
            ) : (
              <ul className="divide-y divide-border/70 overflow-hidden rounded-panel border border-border bg-surface">
                {history.map((entry) => (
                  <li key={entry.analysis_id}>
                    <a
                      href={`/analysis/${entry.analysis_id}`}
                      className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-surface-muted/40"
                    >
                      <FileText className="size-3.5 shrink-0 text-subtle-foreground" aria-hidden />
                      <span className="min-w-0 flex-1 truncate text-[13px]">
                        {entry.question}
                      </span>
                      <span className="shrink-0">
                        <StatusBadge
                          status={
                            entry.status === "completed"
                              ? "verified"
                              : entry.status === "needs_clarification"
                                ? "pending"
                                : entry.status.includes("failed")
                                  ? "failed"
                                  : "processing"
                          }
                          label={humanize(entry.status)}
                        />
                      </span>
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </section>
        ) : null}
      </div>
    </div>
  );
}
