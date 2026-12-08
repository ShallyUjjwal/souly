"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCheck,
  Database,
  Eye,
  Fingerprint,
  KeyRound,
  Loader2,
  RotateCcw,
  Save,
  Sparkles,
  X,
} from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type {
  DatasetSchemaResponse,
  InvalidValueStrategy,
  SchemaAIResponse,
  SchemaColumnInput,
  SchemaColumnState,
  SchemaType,
  SchemaValidationResponse,
} from "@/lib/types";
import { formatInteger } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Alert, ErrorState } from "@/components/ui/feedback";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/overlays";
import { PageHeader } from "@/components/ui/page-header";
import { Progress } from "@/components/ui/progress";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const SCHEMA_TYPES: { value: SchemaType; label: string; hint: string }[] = [
  { value: "string", label: "STRING", hint: "Short text" },
  { value: "text", label: "TEXT", hint: "Long text" },
  { value: "integer", label: "INTEGER", hint: "Whole number (32-bit)" },
  { value: "bigint", label: "BIGINT", hint: "Whole number (64-bit)" },
  { value: "float", label: "FLOAT", hint: "Decimal number" },
  { value: "decimal", label: "DECIMAL", hint: "Exact decimal" },
  { value: "boolean", label: "BOOLEAN", hint: "True / false" },
  { value: "date", label: "DATE", hint: "Calendar date" },
  { value: "timestamp", label: "TIMESTAMP", hint: "Date and time" },
];

const SCHEMA_TYPE_VALUES = new Set<string>(SCHEMA_TYPES.map((item) => item.value));

function asSchemaType(value: string | null | undefined): SchemaType | null {
  return value && SCHEMA_TYPE_VALUES.has(value) ? (value as SchemaType) : null;
}

function toDraft(column: SchemaColumnState): SchemaColumnInput {
  return {
    id: column.id,
    name: column.name,
    final_type: asSchemaType(column.final_type) ?? "string",
    nullable: column.nullable,
    is_primary_key: column.is_primary_key,
    is_unique: column.is_unique,
    excluded: column.excluded,
  };
}

function sameColumns(a: SchemaColumnInput[], b: SchemaColumnInput[]): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

function confidenceLabel(value: number | null): string | null {
  if (value == null) return null;
  return `${Math.round(value * 100)}%`;
}

export default function DatasetSchemaPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [schema, setSchema] = React.useState<DatasetSchemaResponse | null>(null);
  const [drafts, setDrafts] = React.useState<SchemaColumnInput[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [reloadToken, setReloadToken] = React.useState(0);
  const [strategy, setStrategy] = React.useState<InvalidValueStrategy>("reject");
  const [validation, setValidation] = React.useState<SchemaValidationResponse | null>(null);
  const [validating, setValidating] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [actionError, setActionError] = React.useState<string | null>(null);
  const [saved, setSaved] = React.useState(false);
  const [aiBusy, setAiBusy] = React.useState(false);
  const [aiNotice, setAiNotice] = React.useState<string | null>(null);
  const [selectedId, setSelectedId] = React.useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = React.useState(false);

  React.useEffect(() => {
    let alive = true;
    let timer: number | undefined;

    async function load() {
      try {
        const next = await api.getDatasetSchema(params.id);
        if (!alive) return;
        setSchema(next);
        setDrafts(next.columns.map(toDraft));
        setLoadError(null);
        setLoading(false);
        if (next.status === "processing") {
          timer = window.setTimeout(load, 1500);
        }
      } catch (caught) {
        if (!alive) return;
        setLoading(false);
        setLoadError(
          caught instanceof ApiError
            ? caught.friendlyMessage
            : "The schema could not be loaded. Please try again.",
        );
      }
    }

    void load();
    return () => {
      alive = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [params.id, reloadToken]);

  const originalDrafts = React.useMemo(
    () => (schema ? schema.columns.map(toDraft) : []),
    [schema],
  );
  const dirty = schema ? !sameColumns(drafts, originalDrafts) : false;
  const included = drafts.filter((column) => !column.excluded);
  const aiCount = schema?.columns.filter((column) => column.ai_type).length ?? 0;
  const namesValid = drafts.every(
    (column) => /^[a-z_][a-z0-9_]*$/.test(column.name) && column.name.length <= 63,
  );
  const canSubmit = Boolean(schema) && namesValid && (dirty || schema?.schema_status !== "reviewed");

  function updateDraft(id: string, patch: Partial<SchemaColumnInput>) {
    setDrafts((current) =>
      current.map((column) => (column.id === id ? { ...column, ...patch } : column)),
    );
    setValidation(null);
    setSaved(false);
    setActionError(null);
  }

  function setPrimaryKey(column: SchemaColumnInput) {
    const next = !column.is_primary_key;
    updateDraft(column.id, {
      is_primary_key: next,
      is_unique: next ? true : column.is_unique,
      nullable: next ? false : column.nullable,
    });
  }

  function setNullable(column: SchemaColumnInput, nullable: boolean) {
    updateDraft(column.id, {
      nullable,
      is_primary_key: nullable ? false : column.is_primary_key,
    });
  }

  function acceptAi(column: SchemaColumnState) {
    const suggestion = asSchemaType(column.ai_type);
    if (!suggestion) return;
    updateDraft(column.id, { final_type: suggestion });
  }

  function acceptAllAi() {
    if (!schema) return;
    const suggestions = new Map(
      schema.columns
        .map((column) => [column.id, asSchemaType(column.ai_type)] as const)
        .filter((entry): entry is readonly [string, SchemaType] => Boolean(entry[1])),
    );
    if (suggestions.size === 0) return;
    setDrafts((current) =>
      current.map((column) => {
        const suggestion = suggestions.get(column.id);
        return suggestion ? { ...column, final_type: suggestion } : column;
      }),
    );
    setValidation(null);
    setSaved(false);
  }

  async function validateSchema() {
    if (!schema || drafts.length === 0) return;
    setValidating(true);
    setActionError(null);
    try {
      const result = await api.validateDatasetSchema(params.id, drafts, strategy);
      setValidation(result);
      setSaved(false);
    } catch (caught) {
      setActionError(
        caught instanceof ApiError
          ? caught.friendlyMessage
          : "Validation could not be completed.",
      );
    } finally {
      setValidating(false);
    }
  }

  function requestSave() {
    setActionError(null);
    if (!namesValid) {
      setActionError("Use lowercase letters, numbers and underscores for every column name.");
      return;
    }
    if (!dirty && schema?.schema_status === "reviewed") return;
    setConfirmOpen(true);
  }

  async function saveSchema() {
    if (!schema) return;
    setSaving(true);
    setActionError(null);
    try {
      const updated = await api.saveDatasetSchema(
        params.id,
        drafts,
        strategy,
        schema.schema_version,
      );
      setSchema(updated);
      setDrafts(updated.columns.map(toDraft));
      setValidation(null);
      setSaved(true);
      setConfirmOpen(false);
      router.refresh();
    } catch (caught) {
      setConfirmOpen(false);
      if (caught instanceof ApiError) {
        setActionError(caught.friendlyMessage);
        if (
          caught.code === "SCHEMA_VALIDATION_FAILED" &&
          caught.details &&
          typeof caught.details === "object"
        ) {
          setValidation(caught.details as SchemaValidationResponse);
        }
      } else {
        setActionError("The schema could not be saved. Please try again.");
      }
    } finally {
      setSaving(false);
    }
  }

  async function generateAiSuggestions() {
    setAiBusy(true);
    setActionError(null);
    setAiNotice(null);
    try {
      const result: SchemaAIResponse = await api.suggestDatasetSchema(params.id);
      setSchema((current) =>
        current
          ? {
              ...current,
              columns: result.columns,
              ai_generated_at: result.ai_generated_at,
            }
          : current,
      );
      setAiNotice(result.notice);
      if (result.columns.every((column) => !column.ai_type)) {
        setAiNotice("The AI did not propose any changes. Your current schema is unchanged.");
      }
    } catch (caught) {
      setActionError(
        caught instanceof ApiError
          ? caught.friendlyMessage
          : "AI suggestions are unavailable right now.",
      );
    } finally {
      setAiBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-[1180px] space-y-4 px-5 py-10 sm:px-6 lg:px-10" aria-busy="true">
        <Skeleton className="h-3 w-32" />
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-4 w-96 max-w-full" />
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  if (!schema) {
    return (
      <div className="mx-auto w-full max-w-3xl px-5 py-16 sm:px-6 lg:px-10">
        <PageHeader
          breadcrumb={[
            { label: "Datasets", href: "/datasets" },
            { label: "Schema" },
          ]}
          eyebrow="Schema review"
          title="Schema unavailable"
          description="This dataset's schema could not be loaded."
        />
        <ErrorState
          className="mt-6"
          description={loadError}
          onRetry={() => {
            setLoading(true);
            setReloadToken((value) => value + 1);
          }}
        />
      </div>
    );
  }

  if (schema.status === "processing") {
    return (
      <div className="mx-auto w-full max-w-3xl px-5 py-14 sm:px-6 lg:px-10">
        <PageHeader
          breadcrumb={[
            { label: "Datasets", href: "/datasets" },
            { label: schema.name, href: `/datasets/${schema.dataset_id}` },
            { label: "Schema" },
          ]}
          eyebrow="Processing dataset"
          title="Reading your data."
          description="Souly is parsing values, detecting types and building the first profile. This page updates automatically."
        />
        <Card className="mt-8 p-6">
          <div className="flex items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <Loader2 className="size-4 animate-spin text-accent" aria-hidden />
              <div>
                <p className="text-[13px] font-medium capitalize">
                  {schema.processing_stage?.replaceAll("_", " ") ?? "Queued"}
                </p>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  No schema decisions are needed yet.
                </p>
              </div>
            </div>
            <span className="text-sm font-semibold tabular-nums">
              {schema.processing_progress}%
            </span>
          </div>
          <Progress
            className="mt-5"
            value={schema.processing_progress}
            label="Dataset processing progress"
          />
        </Card>
      </div>
    );
  }

  if (schema.status === "failed") {
    return (
      <div className="mx-auto w-full max-w-3xl px-5 py-14 sm:px-6 lg:px-10">
        <PageHeader
          breadcrumb={[
            { label: "Datasets", href: "/datasets" },
            { label: schema.name, href: `/datasets/${schema.dataset_id}` },
            { label: "Schema" },
          ]}
          eyebrow="Processing failed"
          title="This dataset could not be read."
          description={schema.processing_error ?? "The file could not be processed."}
        />
        <Alert className="mt-6" tone="error" title="Nothing was saved">
          Upload the file again, or check that it contains a header row and consistent columns.
        </Alert>
        <Link href="/datasets" className="mt-5 inline-block">
          <Button variant="outline">
            <ArrowLeft aria-hidden /> Back to datasets
          </Button>
        </Link>
      </div>
    );
  }

  const selectedState = schema.columns.find((column) => column.id === selectedId) ?? null;
  const selectedDraft = drafts.find((column) => column.id === selectedId) ?? null;
  const validationByType = new Map(
    (validation?.columns ?? []).map((column) => [column.name, column]),
  );

  const changeSummary: string[] = [];
  for (const original of originalDrafts) {
    const next = drafts.find((column) => column.id === original.id);
    if (!next) continue;
    if (next.name !== original.name) changeSummary.push(`rename ${original.name} → ${next.name}`);
    if (next.excluded && !original.excluded) changeSummary.push(`exclude ${original.name}`);
    if (!next.excluded && original.excluded) changeSummary.push(`include ${original.name}`);
    if (!next.excluded && next.final_type !== original.final_type) {
      changeSummary.push(`${original.name}: ${original.final_type.toUpperCase()} → ${next.final_type.toUpperCase()}`);
    }
  }

  return (
    <div className="mx-auto w-full max-w-[1180px] px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        breadcrumb={[
          { label: "Datasets", href: "/datasets" },
          { label: schema.name, href: `/datasets/${schema.dataset_id}` },
          { label: "Schema" },
        ]}
        eyebrow={
          <span className="flex flex-wrap items-center gap-2">
            Schema review
            <Badge variant={schema.schema_status === "reviewed" ? "success" : "warning"}>
              {schema.schema_status === "reviewed" ? "Approved" : "Needs review"}
            </Badge>
            <span className="text-[11px] font-normal text-subtle-foreground">
              v{schema.schema_version}
            </span>
          </span>
        }
        title="Review every column."
        description={
          <>
            Detected types come from the actual values. AI suggestions are optional. Only the final
            schema you save is used for analysis, reports and SQL.
          </>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Link href={`/datasets/${schema.dataset_id}`}>
              <Button variant="ghost" size="sm">
                <ArrowLeft className="size-3.5" aria-hidden /> Dataset
              </Button>
            </Link>
            <Button variant="outline" size="sm" onClick={() => void validateSchema()} loading={validating}>
              <Check className="size-3.5" aria-hidden /> Validate
            </Button>
            <Button size="sm" onClick={requestSave} loading={saving} disabled={!canSubmit}>
              <Save className="size-3.5" aria-hidden /> Save schema
            </Button>
          </div>
        }
      />

      <div className="mt-6 flex flex-col gap-3 rounded-panel border border-border bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <span className="flex size-9 items-center justify-center rounded-lg border border-border bg-surface-raised text-accent">
            <Database className="size-4" aria-hidden />
          </span>
          <div>
            <p className="text-[13px] font-medium tabular-nums">
              {included.length} included column{included.length === 1 ? "" : "s"}
              {drafts.length !== included.length
                ? ` · ${drafts.length - included.length} excluded`
                : ""}
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {schema.raw_available
                ? "Original values are retained, so type changes never destroy data."
                : "This older dataset has no raw snapshot; validation can only use current typed values."}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void generateAiSuggestions()}
            loading={aiBusy}
          >
            <Sparkles className="size-3.5" aria-hidden />
            {aiCount ? "Ask AI again" : "AI suggestions"}
          </Button>
          <Button variant="ghost" size="sm" onClick={acceptAllAi} disabled={aiCount === 0}>
            <CheckCheck className="size-3.5" aria-hidden /> Accept all AI
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={!dirty}
            onClick={() => {
              setDrafts(originalDrafts);
              setValidation(null);
              setSaved(false);
              setActionError(null);
            }}
          >
            <RotateCcw className="size-3.5" aria-hidden /> Reset
          </Button>
        </div>
      </div>

      {aiNotice ? (
        <Alert className="mt-3" tone="info" title="AI suggestions are advisory">
          {aiNotice}
        </Alert>
      ) : null}

      {!namesValid ? (
        <Alert className="mt-3" tone="warning" title="Check column names">
          Names must start with a letter or underscore and contain only lowercase letters,
          numbers and underscores.
        </Alert>
      ) : null}

      {actionError ? (
        <ErrorState
          className="mt-4"
          title="Schema action failed"
          description={actionError}
        />
      ) : null}

      {saved ? (
        <Alert className="mt-4" tone="success" title="Schema saved">
          Version {schema.schema_version} is now used everywhere.{" "}
          <Link
            href={`/datasets/${schema.dataset_id}`}
            className="font-medium underline underline-offset-2"
          >
            Explore the dataset
          </Link>
          .
        </Alert>
      ) : null}

      {validation ? (
        <Card className="mt-4 p-5" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-semibold">Validation</h2>
            <Badge variant={validation.can_save ? "success" : "destructive"}>
              {validation.can_save ? "Ready to save" : `${validation.errors.length} blocking issue${validation.errors.length === 1 ? "" : "s"}`}
            </Badge>
          </div>
          {validation.errors.length > 0 ? (
            <ul className="mt-3 space-y-1.5">
              {validation.errors.map((error) => (
                <li key={error} className="flex items-start gap-2 text-xs text-destructive">
                  <X className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                  {error}
                </li>
              ))}
            </ul>
          ) : null}
          {validation.warnings.length > 0 ? (
            <ul className="mt-3 space-y-1.5">
              {validation.warnings.map((warning) => (
                <li key={warning} className="flex items-start gap-2 text-xs text-warning">
                  <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                  {warning}
                </li>
              ))}
            </ul>
          ) : null}
          <div className="mt-4 overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-xs">
              <thead className="border-b border-border text-[11px] uppercase tracking-[0.06em] text-subtle-foreground">
                <tr>
                  <th className="py-2 pr-4 font-medium">Column</th>
                  <th className="py-2 pr-4 font-medium">Final type</th>
                  <th className="py-2 pr-4 font-medium">Invalid</th>
                  <th className="py-2 pr-4 font-medium">NULLs</th>
                  <th className="py-2 font-medium">Duplicates</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/70">
                {validation.columns.map((column) => (
                  <tr key={column.name}>
                    <td className="py-2.5 pr-4 font-mono text-[12px]">{column.name}</td>
                    <td className="py-2.5 pr-4 uppercase">{column.final_type}</td>
                    <td className={cn("py-2.5 pr-4 tabular-nums", column.invalid_count > 0 && "text-destructive")}>
                      {formatInteger(column.invalid_count)}
                      {column.invalid_samples.length > 0 ? (
                        <span className="ml-1 text-subtle-foreground">
                          ({column.invalid_samples.slice(0, 2).join(", ")})
                        </span>
                      ) : null}
                    </td>
                    <td className="py-2.5 pr-4 tabular-nums">{formatInteger(column.null_count)}</td>
                    <td className="py-2.5 tabular-nums">{formatInteger(column.duplicate_count)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : null}

      <Card className="mt-4 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1080px] text-left">
            <caption className="sr-only">
              Detected, AI-suggested and final schema for every uploaded column
            </caption>
            <thead className="border-b border-border bg-surface-raised text-[11px] uppercase tracking-[0.07em] text-subtle-foreground">
              <tr>
                <th scope="col" className="px-4 py-3 font-medium">Column</th>
                <th scope="col" className="px-4 py-3 font-medium">Detected type</th>
                <th scope="col" className="px-4 py-3 font-medium">AI suggestion</th>
                <th scope="col" className="px-4 py-3 font-medium">Final type</th>
                <th scope="col" className="px-4 py-3 text-center font-medium">Nullable</th>
                <th scope="col" className="px-4 py-3 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/70">
              {schema.columns.map((column) => {
                const draft = drafts.find((item) => item.id === column.id);
                if (!draft) return null;
                const result = validationByType.get(draft.name);
                const issueCount =
                  column.issues.length +
                  (result?.issues.length ?? 0) +
                  (result?.invalid_count ? 1 : 0);
                const aiType = asSchemaType(column.ai_type);

                return (
                  <tr
                    key={column.id}
                    className={cn(
                      "align-top transition-colors",
                      draft.excluded && "bg-surface-muted/40 opacity-65",
                    )}
                  >
                    <td className="w-[250px] px-4 py-3">
                      <Input
                        value={draft.name}
                        onChange={(event) =>
                          updateDraft(column.id, {
                            name: event.target.value.toLowerCase().replace(/\s+/g, "_"),
                          })
                        }
                        aria-label={`Column name for ${column.original_name}`}
                        className="h-8 font-mono text-[12px]"
                        maxLength={63}
                      />
                      {draft.name !== column.original_name ? (
                        <p className="mt-1 text-[11px] text-subtle-foreground">
                          was <span className="font-mono">{column.original_name}</span>
                        </p>
                      ) : null}
                      {issueCount > 0 && !draft.excluded ? (
                        <button
                          type="button"
                          onClick={() => setSelectedId(column.id)}
                          className="mt-1.5 flex items-center gap-1 text-left text-[11px] text-warning hover:underline"
                        >
                          <AlertTriangle className="size-3" aria-hidden />
                          {issueCount} warning{issueCount === 1 ? "" : "s"}
                        </button>
                      ) : null}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant="outline" className="font-mono uppercase">
                          {column.detected_type}
                        </Badge>
                        {confidenceLabel(column.confidence) ? (
                          <span className="text-[11px] tabular-nums text-subtle-foreground">
                            {confidenceLabel(column.confidence)}
                          </span>
                        ) : null}
                      </div>
                      {column.role ? (
                        <p className="mt-1 text-[11px] text-muted-foreground">
                          {column.role.replaceAll("_", " ")}
                        </p>
                      ) : null}
                      {column.primary_key_candidate ? (
                        <p className="mt-0.5 flex items-center gap-1 text-[11px] text-accent">
                          <KeyRound className="size-3" aria-hidden /> Key candidate
                        </p>
                      ) : null}
                    </td>
                    <td className="px-4 py-3">
                      {aiType ? (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant={aiType === draft.final_type ? "success" : "accent"} className="font-mono uppercase">
                            {aiType}
                          </Badge>
                          {aiType !== draft.final_type ? (
                            <button
                              type="button"
                              onClick={() => acceptAi(column)}
                              className="rounded px-1.5 py-0.5 text-[11px] font-medium text-accent hover:bg-accent-muted"
                            >
                              Use
                            </button>
                          ) : null}
                        </div>
                      ) : (
                        <span className="text-xs text-subtle-foreground">—</span>
                      )}
                    </td>
                    <td className="w-[160px] px-4 py-3">
                      <Select
                        value={draft.final_type}
                        aria-label={`Final type for ${draft.name}`}
                        disabled={draft.excluded}
                        onChange={(event) =>
                          updateDraft(column.id, {
                            final_type: event.target.value as SchemaType,
                          })
                        }
                        className="h-8 text-[12px]"
                      >
                        {SCHEMA_TYPES.map((type) => (
                          <option key={type.value} value={type.value}>
                            {type.label}
                          </option>
                        ))}
                      </Select>
                    </td>
                    <td className="px-4 py-3 text-center">
                      <input
                        type="checkbox"
                        checked={draft.nullable}
                        disabled={draft.excluded || draft.is_primary_key}
                        aria-label={`Allow NULL values in ${draft.name}`}
                        onChange={(event) => setNullable(draft, event.target.checked)}
                        className="size-4 cursor-pointer accent-[var(--accent)] disabled:cursor-not-allowed"
                      />
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap items-center justify-end gap-1">
                        <button
                          type="button"
                          aria-pressed={draft.is_primary_key}
                          title="Primary key (implies non-null and unique)"
                          onClick={() => setPrimaryKey(draft)}
                          className={cn(
                            "rounded-md border p-1.5 transition-colors",
                            draft.is_primary_key
                              ? "border-accent/40 bg-accent-muted text-accent"
                              : "border-border text-muted-foreground hover:bg-surface-muted",
                          )}
                        >
                          <KeyRound className="size-3.5" aria-hidden />
                          <span className="sr-only">Primary key</span>
                        </button>
                        <button
                          type="button"
                          aria-pressed={draft.is_unique}
                          title="Unique values"
                          onClick={() =>
                            updateDraft(column.id, { is_unique: !draft.is_unique })
                          }
                          className={cn(
                            "rounded-md border p-1.5 transition-colors",
                            draft.is_unique
                              ? "border-accent/40 bg-accent-muted text-accent"
                              : "border-border text-muted-foreground hover:bg-surface-muted",
                          )}
                        >
                          <Fingerprint className="size-3.5" aria-hidden />
                          <span className="sr-only">Unique</span>
                        </button>
                        <button
                          type="button"
                          title="Inspect sample values and detection evidence"
                          onClick={() => setSelectedId(column.id)}
                          className="rounded-md border border-border p-1.5 text-muted-foreground transition-colors hover:bg-surface-muted"
                        >
                          <Eye className="size-3.5" aria-hidden />
                          <span className="sr-only">Samples</span>
                        </button>
                        <button
                          type="button"
                          aria-pressed={draft.excluded}
                          title={draft.excluded ? "Include this column" : "Exclude this column"}
                          onClick={() =>
                            updateDraft(column.id, {
                              excluded: !draft.excluded,
                              is_primary_key: false,
                              is_unique: false,
                            })
                          }
                          className={cn(
                            "rounded-md border px-2 py-1.5 text-[11px] font-medium transition-colors",
                            draft.excluded
                              ? "border-destructive/40 bg-destructive-muted text-destructive"
                              : "border-border text-muted-foreground hover:bg-surface-muted",
                          )}
                        >
                          {draft.excluded ? "Include" : "Exclude"}
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <Card className="mt-4 flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="text-[13px] font-medium">Invalid value handling</p>
          <p className="mt-0.5 max-w-xl text-xs leading-5 text-muted-foreground">
            Values that cannot be converted are never changed silently. Reject blocks the save;
            convert to NULL requires this explicit choice and is shown in validation.
          </p>
          <div className="mt-3 flex flex-wrap gap-4">
            <label className="flex cursor-pointer items-center gap-2 text-xs">
              <input
                type="radio"
                name="invalid-strategy"
                checked={strategy === "reject"}
                onChange={() => {
                  setStrategy("reject");
                  setValidation(null);
                }}
                className="accent-[var(--accent)]"
              />
              Reject invalid values (recommended)
            </label>
            <label className="flex cursor-pointer items-center gap-2 text-xs">
              <input
                type="radio"
                name="invalid-strategy"
                checked={strategy === "null"}
                onChange={() => {
                  setStrategy("null");
                  setValidation(null);
                }}
                className="accent-[var(--accent)]"
              />
              Convert invalid values to NULL
            </label>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <Button variant="outline" onClick={() => void validateSchema()} loading={validating}>
            <Check aria-hidden /> Validate
          </Button>
          <Button onClick={requestSave} loading={saving} disabled={!canSubmit}>
            <Save aria-hidden /> Save schema
          </Button>
        </div>
      </Card>

      <Modal
        open={selectedId !== null}
        onClose={() => setSelectedId(null)}
        title={selectedState ? `Column: ${selectedDraft?.name ?? selectedState.name}` : "Column details"}
        description="Measured values, detection evidence and warnings. Nothing here changes data."
        size="lg"
        footer={
          <Button variant="outline" size="sm" onClick={() => setSelectedId(null)}>
            Close
          </Button>
        }
      >
        {selectedState && selectedDraft ? (
          <div className="space-y-5 text-sm">
            <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
              {[
                { label: "Detected", value: selectedState.detected_type.toUpperCase() },
                { label: "Final", value: selectedDraft.final_type.toUpperCase() },
                { label: "Distinct", value: formatInteger(selectedState.distinct_count) },
                { label: "Unique", value: `${selectedState.unique_percentage.toFixed(1)}%` },
                { label: "Nulls", value: formatInteger(selectedState.null_count) },
                { label: "Null %", value: `${selectedState.null_percentage.toFixed(1)}%` },
                { label: "Min", value: selectedState.min_value ?? "—" },
                { label: "Max", value: selectedState.max_value ?? "—" },
              ].map((item) => (
                <div key={item.label}>
                  <dt className="text-[10px] uppercase tracking-[0.08em] text-subtle-foreground">
                    {item.label}
                  </dt>
                  <dd className="mt-0.5 truncate text-[13px] tabular-nums">{item.value}</dd>
                </div>
              ))}
            </dl>

            <section>
              <h3 className="text-xs font-semibold uppercase tracking-[0.06em] text-subtle-foreground">
                Sample values
              </h3>
              {selectedState.sample_values.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {selectedState.sample_values.map((value, index) => (
                    <code
                      key={`${String(value)}-${index}`}
                      className="max-w-full truncate rounded border border-border bg-surface-raised px-2 py-1 text-[11px]"
                    >
                      {String(value)}
                    </code>
                  ))}
                </div>
              ) : (
                <p className="mt-1 text-xs text-muted-foreground">No non-null values.</p>
              )}
            </section>

            {selectedState.date_patterns.length > 0 ? (
              <section>
                <h3 className="text-xs font-semibold uppercase tracking-[0.06em] text-subtle-foreground">
                  Date patterns
                </h3>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {selectedState.date_patterns.map((pattern) => (
                    <Badge key={pattern} variant="outline" className="font-mono">
                      {pattern}
                    </Badge>
                  ))}
                </div>
              </section>
            ) : null}

            {selectedState.candidates.length > 0 ? (
              <section>
                <h3 className="text-xs font-semibold uppercase tracking-[0.06em] text-subtle-foreground">
                  Conversion evidence
                </h3>
                <ul className="mt-2 divide-y divide-border/70 rounded-control border border-border">
                  {selectedState.candidates.map((candidate) => (
                    <li key={candidate.type} className="flex items-center justify-between gap-3 px-3 py-2 text-xs">
                      <span className="font-mono uppercase">{candidate.type}</span>
                      <span className="text-muted-foreground tabular-nums">
                        {formatInteger(candidate.valid_count)} valid ·{" "}
                        {formatInteger(candidate.invalid_count)} invalid
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            {selectedState.invalid_count > 0 ? (
              <Alert tone="warning" title={`${formatInteger(selectedState.invalid_count)} detected invalid value(s)`}>
                Representative values:{" "}
                {selectedState.invalid_samples.length
                  ? selectedState.invalid_samples.map(String).join(", ")
                  : "not available"}
              </Alert>
            ) : null}

            {selectedState.issues.length > 0 ? (
              <ul className="space-y-1.5">
                {selectedState.issues.map((issue) => (
                  <li key={issue} className="flex items-start gap-2 text-xs text-muted-foreground">
                    <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" aria-hidden />
                    {issue}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </Modal>

      <Modal
        open={confirmOpen}
        onClose={() => {
          if (!saving) setConfirmOpen(false);
        }}
        title="Apply this schema?"
        description="The typed table is rebuilt from the retained raw values. Excluded columns are removed from the analytical table but remain in the raw snapshot."
        size="md"
        footer={
          <>
            <Button variant="outline" size="sm" onClick={() => setConfirmOpen(false)} disabled={saving}>
              Cancel
            </Button>
            <Button size="sm" onClick={() => void saveSchema()} loading={saving}>
              <Save className="size-3.5" aria-hidden /> Save version {schema.schema_version + 1}
            </Button>
          </>
        }
      >
        <div className="space-y-3 text-sm">
          <p className="text-xs leading-5 text-muted-foreground">
            Every future question, report and SQL query will use this final schema. AI suggestions
            will never overwrite it.
          </p>
          {changeSummary.length > 0 ? (
            <ul className="space-y-1.5 rounded-control border border-border bg-surface-raised p-3">
              {changeSummary.map((change) => (
                <li key={change} className="text-xs">
                  {change}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted-foreground">No structural changes detected.</p>
          )}
          {strategy === "null" ? (
            <Alert tone="warning" title="Explicit NULL conversion">
              Values that cannot be converted will be stored as NULL. The raw upload remains intact.
            </Alert>
          ) : null}
        </div>
      </Modal>
    </div>
  );
}
