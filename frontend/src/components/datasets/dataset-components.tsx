"use client";

import * as React from "react";
import Link from "next/link";
import {
  Upload,
  Hash,
  Type,
  CalendarDays,
  ToggleLeft,
  HelpCircle,
  Table2,
  KeyRound,
  BarChart3,
  Tags,
  Loader2,
  CheckCircle2,
  XCircle,
  AlertTriangle,
} from "lucide-react";
import type {
  ColumnProfile,
  ColumnRole,
  Dataset,
  DatasetColumn,
  DatasetDetail,
  DatasetProfileData,
  DatasetStatus,
  DatasetUploadResponse,
  WorkbookInspectResponse,
  WorkbookUploadResponse,
} from "@/lib/types";
import { api, ApiError } from "@/lib/api";
import { countLabel, formatCompact, formatDate, formatHealthPercent, formatInteger } from "@/lib/format";
import { notifyGuestUsageChanged } from "@/lib/guest-events";
import { profileHealthTone, profileMissingPercent } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Modal } from "@/components/ui/overlays";
import { cn } from "@/lib/utils";

// ------------------------------------------------------------ Status badge
export function DatasetStatusBadge({ status }: { status: DatasetStatus }) {
  const map: Record<
    DatasetStatus,
    { label: string; variant: "success" | "warning" | "destructive"; icon: React.ComponentType<{ className?: string }> }
  > = {
    ready: { label: "Ready", variant: "success", icon: CheckCircle2 },
    processing: { label: "Processing", variant: "warning", icon: Loader2 },
    failed: { label: "Failed", variant: "destructive", icon: XCircle },
  };
  const ui = map[status];
  const Icon = ui.icon;
  return (
    <Badge variant={ui.variant}>
      <Icon className={cn("size-3", status === "processing" && "animate-spin")} aria-hidden />
      {ui.label}
    </Badge>
  );
}

// ------------------------------------------------------------- Dataset card
export function DatasetCard({ dataset }: { dataset: Dataset | DatasetDetail }) {
  // Only DatasetDetail carries columns; list summaries don't (by design).
  const columns: DatasetColumn[] | undefined =
    "columns" in dataset ? (dataset as DatasetDetail).columns : undefined;
  const typeCounts = React.useMemo(() => {
    const counts = { numeric: 0, string: 0, date: 0, boolean: 0 };
    for (const c of columns ?? []) {
      const t = c.type.toLowerCase();
      if (t === "numeric" || t === "integer" || t === "float" || t === "decimal") counts.numeric += 1;
      else if (t === "date" || t === "datetime" || t === "timestamp") counts.date += 1;
      else if (t === "boolean") counts.boolean += 1;
      else counts.string += 1;
    }
    return counts;
  }, [columns]);

  return (
    <Card className="group transition-shadow hover:shadow-md">
      <Link
        href={`/datasets/${dataset.id}`}
        className="flex h-full flex-col p-5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring rounded-xl"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="truncate text-sm font-semibold tracking-tight group-hover:text-accent">
              {dataset.name}
            </h3>
            <p className="mt-0.5 truncate text-xs text-muted-foreground">
              {dataset.original_filename}
            </p>
          </div>
          <DatasetStatusBadge status={dataset.status} />
        </div>

        <dl className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <div className="flex items-center gap-1">
            <dt className="sr-only">Rows</dt>
            <dd className="tabular-nums">
              {countLabel(dataset.row_count, "row", "rows", formatCompact)}
            </dd>
          </div>
          <div className="flex items-center gap-1">
            <dt className="sr-only">Columns</dt>
            <dd className="tabular-nums">{countLabel(dataset.column_count, "column")}</dd>
          </div>
          <div>
            <dt className="sr-only">Uploaded</dt>
            <dd>{formatDate(dataset.created_at)}</dd>
          </div>
        </dl>

        {columns && columns.length > 0 ? (
          <div className="mt-4 flex items-center gap-3 border-t border-border pt-3 text-xs text-subtle-foreground">
            <span className="flex items-center gap-1">
              <BarChart3 className="size-3" aria-hidden /> {typeCounts.numeric} numeric
            </span>
            <span className="flex items-center gap-1">
              <Tags className="size-3" aria-hidden /> {typeCounts.string} text
            </span>
            <span className="flex items-center gap-1">
              <CalendarDays className="size-3" aria-hidden /> {typeCounts.date} date
            </span>
          </div>
        ) : null}
      </Link>
    </Card>
  );
}

// ----------------------------------------------------------- Dataset health
const QUALITY_FLAG_LIMIT = 4;

/**
 * Dataset health card driven by the backend profile. All numbers are factual
 * observations from profiling; flags are phrased neutrally, never as blame.
 */
export function DatasetHealthCard({ profile }: { profile: DatasetProfileData }) {
  const tone = profileHealthTone(profile.quality, profile.dataset);
  const toneText =
    tone === "good" ? "text-success" : tone === "ok" ? "text-warning" : "text-destructive";
  const missingPct = profileMissingPercent(profile.quality, profile.dataset);
  const q = profile.quality;

  const flags: string[] = [];
  for (const col of q.high_null_columns.slice(0, QUALITY_FLAG_LIMIT)) {
    flags.push(`"${col}" is missing on a large share of rows.`);
  }
  if (q.duplicate_rows > 0) {
    flags.push(
      `${formatInteger(q.duplicate_rows)} duplicate row${q.duplicate_rows === 1 ? "" : "s"} (${formatHealthPercent(q.duplicate_percentage)}).`,
    );
  }
  for (const col of q.constant_columns.slice(0, QUALITY_FLAG_LIMIT)) {
    flags.push(`"${col}" has the same value on every row.`);
  }
  for (const col of q.suspected_mixed_type_columns.slice(0, QUALITY_FLAG_LIMIT)) {
    flags.push(`"${col}" may mix value types.`);
  }

  return (
    <Card>
      <div className="flex items-center justify-between gap-3 p-5 pb-3">
        <h2 className="text-sm font-semibold tracking-tight">Dataset health</h2>
        {q.quality_score != null ? (
          <span
            className={cn(
              "rounded-full border px-2 py-0.5 text-[11px] font-medium tabular-nums",
              q.quality_band === "good"
                ? "border-success/30 bg-success-muted text-success"
                : q.quality_band === "fair"
                  ? "border-warning/30 bg-warning-muted text-warning"
                  : "border-destructive/30 bg-destructive-muted text-destructive",
            )}
            title="Heuristic quality score from measured missing values, duplicates and column flags. Not a business-correctness guarantee."
          >
            Quality {Math.round(q.quality_score)}/100
          </span>
        ) : null}
      </div>
      <div className="px-5 pb-5">
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
          <div>
            <dt className="text-xs text-muted-foreground">Missing values</dt>
            <dd className={cn("mt-0.5 text-lg font-semibold tabular-nums", toneText)}>
              {formatHealthPercent(missingPct)}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">Duplicate rows</dt>
            <dd className="mt-0.5 text-lg font-semibold tabular-nums">
              {formatHealthPercent(q.duplicate_percentage)}
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">Columns</dt>
            <dd className="mt-0.5 text-lg font-semibold tabular-nums">{profile.dataset.columns}</dd>
          </div>
          <div>
            <dt className="text-xs text-muted-foreground">Rows</dt>
            <dd className="mt-0.5 text-lg font-semibold tabular-nums">{formatCompact(profile.dataset.rows)}</dd>
          </div>
        </dl>
        {flags.length > 0 ? (
          <ul className="mt-4 space-y-1.5 border-t border-border pt-3">
            {flags.map((flag) => (
              <li key={flag} className="flex items-start gap-2 text-xs text-muted-foreground">
                <span className="mt-1 size-1 shrink-0 rounded-full bg-subtle-foreground" aria-hidden />
                {flag}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </Card>
  );
}

// -------------------------------------------------------------- Column list
const ROLE_ICONS: Record<ColumnRole, React.ComponentType<{ className?: string }>> = {
  likely_identifier: KeyRound,
  likely_measure: BarChart3,
  likely_dimension: Tags,
  categorical: Tags,
  date: CalendarDays,
  boolean: ToggleLeft,
  text: Type,
};

const TYPE_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  numeric: Hash,
  integer: Hash,
  float: Hash,
  decimal: Hash,
  string: Type,
  text: Type,
  date: CalendarDays,
  datetime: CalendarDays,
  timestamp: CalendarDays,
  boolean: ToggleLeft,
};

function typeIcon(t: string): React.ComponentType<{ className?: string }> {
  return TYPE_ICONS[t.toLowerCase()] ?? HelpCircle;
}

/** Column list from the profile when available; plain detail columns otherwise. */
export function ColumnList({
  profile,
  columns,
}: {
  profile?: DatasetProfileData;
  columns: DatasetColumn[];
}) {
  const rows: { name: string; type: string; role: ColumnRole | null; nullPct: number }[] =
    profile
      ? profile.column_profiles.map((cp: ColumnProfile) => ({
          name: cp.name,
          type: cp.type,
          role: cp.role,
          nullPct: cp.null_percentage,
        }))
      : columns.map((c) => ({ name: c.name, type: c.type, role: null, nullPct: 0 }));

  return (
    <Card>
      <div className="flex items-center justify-between p-5 pb-3">
        <h2 className="text-sm font-semibold tracking-tight">Columns</h2>
        <span className="text-xs text-muted-foreground">{rows.length}</span>
      </div>
      <ul className="divide-y divide-border/70 border-t border-border">
        {rows.map((col) => {
          const RoleIcon = col.role ? ROLE_ICONS[col.role] : Table2;
          const TypeIcon = typeIcon(col.type);
          return (
            <li key={col.name} className="flex items-center gap-3 px-5 py-2.5">
              <RoleIcon className="size-3.5 shrink-0 text-subtle-foreground" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate font-mono text-[13px]">{col.name}</p>
                {col.nullPct >= 50 ? (
                  <p className="text-[11px] text-warning">
                    Missing on {formatHealthPercent(col.nullPct)} of rows
                  </p>
                ) : null}
              </div>
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <TypeIcon className="size-3.5" aria-hidden />
                {col.type}
              </span>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

// ----------------------------------------------------------- Upload dataset
/**
 * Real uploader: stages the file with background processing, then the parent
 * navigates to the schema review page, which shows live progress.
 */
export function UploadDatasetButton({
  onUploaded,
  onImported,
}: {
  onUploaded?: (dataset: DatasetUploadResponse) => void;
  /** Workbook import finished; the parent list can refetch in place. */
  onImported?: () => void;
}) {
  const inputRef = React.useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [pending, setPending] = React.useState<{
    file: File;
    inspect: WorkbookInspectResponse;
  } | null>(null);
  const [selected, setSelected] = React.useState<string[]>([]);
  const [result, setResult] = React.useState<WorkbookUploadResponse | null>(null);

  const reset = React.useCallback(() => {
    setPending(null);
    setSelected([]);
    setResult(null);
    setError(null);
    setUploading(false);
  }, []);

  const closeModal = React.useCallback(() => {
    if (!uploading) reset();
  }, [uploading, reset]);

  const maxSheets = pending?.inspect.max_sheets ?? 20;
  const tooMany = selected.length > maxSheets;

  function toggleSheet(name: string) {
    setSelected((previous) =>
      previous.includes(name)
        ? previous.filter((item) => item !== name)
        : [...previous, name],
    );
  }

  async function handleFile(file: File) {
    setUploading(true);
    setError(null);
    setResult(null);
    try {
      if (isWorkbookFile(file)) {
        // Only a workbook with a real choice needs the picker. A single-sheet
        // workbook keeps the original one-request background upload.
        const inspect = await api.inspectDatasetWorkbook(file);
        if (inspect.sheets.length > 1) {
          setPending({ file, inspect });
          setSelected(
            inspect.sheets
              .filter((sheet) => sheet.row_count > 0 && sheet.column_count > 0)
              .slice(0, inspect.max_sheets)
              .map((sheet) => sheet.name),
          );
          return;
        }
      }
      const created = await api.uploadDataset(file, true);
      notifyGuestUsageChanged();
      onUploaded?.(created);
    } catch (e) {
      setError(uploadErrorMessage(e));
    } finally {
      setUploading(false);
    }
  }

  async function importSelected() {
    if (!pending || selected.length === 0 || tooMany) return;
    setUploading(true);
    setError(null);
    try {
      setResult(await api.uploadWorkbook(pending.file, selected));
      notifyGuestUsageChanged();
      onImported?.();
    } catch (e) {
      setError(uploadErrorMessage(e));
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="relative">
      <input
        ref={inputRef}
        type="file"
        accept=".csv,.json,.xlsx,.xls,text/csv,application/json,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
        className="sr-only"
        aria-label="Upload dataset file"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = ""; // allow re-selecting the same file
          if (file) void handleFile(file);
        }}
      />
      <Button
        onClick={() => inputRef.current?.click()}
        disabled={uploading}
        aria-haspopup="dialog"
        loading={uploading}
      >
        {uploading ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}
        {uploading ? "Uploading…" : "Upload dataset"}
      </Button>
      {error && !pending ? (
        <div
          role="alert"
          className="absolute right-0 z-20 mt-2 flex w-72 items-start gap-2 rounded-lg border border-destructive/30 bg-surface p-3 shadow-lg"
        >
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
          <p className="text-xs leading-relaxed text-destructive">{error}</p>
        </div>
      ) : null}

      <Modal
        open={pending !== null}
        onClose={closeModal}
        title={result ? "Import complete" : "Choose worksheets"}
        description={
          result
            ? undefined
            : "Each selected worksheet becomes its own dataset. Nothing is combined."
        }
        footer={
          result ? (
            <Button onClick={reset}>Done</Button>
          ) : (
            <>
              <Button variant="outline" onClick={reset} disabled={uploading}>
                Cancel
              </Button>
              <Button
                onClick={importSelected}
                disabled={uploading || selected.length === 0 || tooMany}
                loading={uploading}
              >
                {uploading
                  ? "Importing…"
                  : `Import ${selected.length} ${
                      selected.length === 1 ? "worksheet" : "worksheets"
                    }`}
              </Button>
            </>
          )
        }
      >
        {error ? (
          <div
            role="alert"
            className="mb-4 flex items-start gap-2 rounded-lg border border-destructive/30 bg-surface p-3"
          >
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden />
            <p className="text-xs leading-relaxed text-destructive">{error}</p>
          </div>
        ) : null}

        {result ? (
          <div className="space-y-4">
            <p className="text-sm text-muted-foreground">
              {result.imported_count} of {" "}
              {result.imported_count + result.failed_count} selected worksheets imported from{" "}
              {result.filename}.
            </p>
            {result.datasets.length ? (
              <ul className="divide-y divide-border/70">
                {result.datasets.map((dataset) => (
                  <li
                    key={dataset.id}
                    className="flex items-baseline justify-between gap-3 py-2"
                  >
                    <Link
                      href={`/datasets/${dataset.id}/schema`}
                      className="min-w-0 break-words text-sm font-medium underline-offset-4 hover:underline"
                    >
                      {dataset.name}
                    </Link>
                    <span className="shrink-0 text-xs text-muted-foreground">
                      {countLabel(dataset.row_count, "row")} ·{" "}
                      {countLabel(dataset.column_count, "column")}
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
            {result.errors.length ? (
              <div className="rounded-lg border border-border bg-surface-raised p-3">
                <p className="text-xs font-medium">Not imported</p>
                <ul className="mt-1.5 space-y-1">
                  {result.errors.map((sheetError) => (
                    <li
                      key={sheetError.sheet_name}
                      className="text-xs leading-relaxed text-muted-foreground"
                    >
                      <span className="font-medium text-foreground">
                        {sheetError.sheet_name}
                      </span>
                      {" — "}
                      {sheetError.message}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        ) : (
          <div className="space-y-3">
            {pending ? (
              <p className="text-xs text-muted-foreground">
                {pending.inspect.filename} ·{" "}
                {countLabel(pending.inspect.sheet_count, "worksheet")} · up to {maxSheets} per
                import
              </p>
            ) : null}
            <ul className="divide-y divide-border/70">
              {pending?.inspect.sheets.map((sheet) => {
                const empty = sheet.row_count === 0 || sheet.column_count === 0;
                return (
                  <li key={sheet.name}>
                    <label
                      className={cn(
                        "flex items-start gap-3 py-2.5",
                        empty ? "opacity-60" : "cursor-pointer",
                      )}
                    >
                      <input
                        type="checkbox"
                        className="mt-1 size-4 shrink-0 accent-foreground"
                        checked={selected.includes(sheet.name)}
                        disabled={empty || uploading}
                        onChange={() => toggleSheet(sheet.name)}
                      />
                      <span className="min-w-0 flex-1">
                        <span className="flex items-baseline justify-between gap-3">
                          <span className="truncate text-sm font-medium">{sheet.name}</span>
                          <span className="shrink-0 text-xs text-muted-foreground">
                            {empty
                              ? "No data rows"
                              : `${countLabel(sheet.row_count, "row")} · ${countLabel(
                                  sheet.column_count,
                                  "column",
                                )}`}
                          </span>
                        </span>
                        {sheet.columns.length ? (
                          <span className="mt-0.5 block truncate font-mono text-[11px] text-subtle-foreground">
                            {sheet.columns.slice(0, 4).join(", ")}
                            {sheet.columns.length > 4 ? "…" : ""}
                          </span>
                        ) : null}
                      </span>
                    </label>
                  </li>
                );
              })}
            </ul>
            {tooMany ? (
              <p className="text-xs text-warning">
                Select at most {maxSheets} worksheets per import.
              </p>
            ) : null}
          </div>
        )}
      </Modal>
    </div>
  );
}

function isWorkbookFile(file: File) {
  const name = file.name.toLowerCase();
  return name.endsWith(".xlsx") || name.endsWith(".xls");
}

function uploadErrorMessage(error: unknown) {
  return error instanceof ApiError
    ? error.friendlyMessage
    : "The upload failed. Please try again.";
}
