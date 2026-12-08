"use client";

import * as React from "react";
import { Check, Loader2, RotateCcw, ShieldAlert, Sparkles } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type {
  DatasetSemanticsResponse,
  SemanticColumnState,
  SemanticOverrideInput,
  SemanticRole,
  SemanticType,
} from "@/lib/types";
import { Alert, ErrorState } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";

export const SEMANTIC_TYPE_LABELS: Record<SemanticType, string> = {
  id: "Identifier",
  name: "Person name",
  email: "Email",
  phone: "Phone number",
  address: "Address",
  date: "Date",
  datetime: "Date & time",
  boolean: "Yes / no flag",
  category: "Category",
  currency: "Currency amount",
  percentage: "Percentage",
  numeric_measure: "Numeric measure",
  text: "Free text",
  geographic: "Geographic",
  url: "URL",
  unknown: "Unknown",
};

export const ROLE_LABELS: Record<SemanticRole, string> = {
  identifier: "Identifier",
  dimension: "Dimension",
  measure: "Measure",
  time: "Time",
  attribute: "Attribute",
};

const LOW_CONFIDENCE = 0.7;

type Draft = { semantic_type: SemanticType | null; role: SemanticRole | null };

function draftOf(column: SemanticColumnState): Draft {
  return { semantic_type: column.override_semantic_type, role: column.override_role };
}

function confidenceTone(value: number): string {
  if (value >= 0.85) return "bg-success";
  if (value >= LOW_CONFIDENCE) return "bg-accent";
  return "bg-warning";
}

export function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  return (
    <div className="flex items-center gap-2" title={`${pct}% confidence`}>
      <div
        className="h-1.5 w-16 overflow-hidden rounded-full bg-surface-muted"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        aria-label="Detection confidence"
      >
        <div className={`h-full rounded-full ${confidenceTone(value)}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="tabular-nums text-muted-foreground">{pct}%</span>
    </div>
  );
}

function sourceLabel(source: SemanticColumnState["detection"]["source"]): string {
  return source === "rules+ai" ? "Rules + AI" : source === "ai" ? "AI only" : "Rules";
}

export function SemanticReview({ datasetId, canEdit = true }: { datasetId: string; canEdit?: boolean }) {
  const [data, setData] = React.useState<DatasetSemanticsResponse | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [drafts, setDrafts] = React.useState<Record<string, Draft>>({});
  const [rowErrors, setRowErrors] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState<"ai" | "save" | null>(null);
  const [notice, setNotice] = React.useState<string | null>(null);

  const load = React.useCallback(async () => {
    setError(null);
    try {
      const response = await api.getDatasetSemantics(datasetId);
      setData(response);
      setDrafts({});
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "Column meanings could not be loaded.");
    }
  }, [datasetId]);

  React.useEffect(() => {
    void load();
  }, [load]);

  const changed = React.useMemo(() => {
    if (!data) return [] as SemanticOverrideInput[];
    return data.columns
      .filter((c) => drafts[c.id])
      .filter((c) => {
        const d = drafts[c.id];
        return d.semantic_type !== c.override_semantic_type || d.role !== c.override_role;
      })
      .map((c) => ({ column_id: c.id, semantic_type: drafts[c.id].semantic_type, role: drafts[c.id].role }));
  }, [data, drafts]);

  function setDraft(column: SemanticColumnState, patch: Partial<Draft>) {
    setDrafts((prev) => ({ ...prev, [column.id]: { ...(prev[column.id] ?? draftOf(column)), ...patch } }));
    setRowErrors((prev) => {
      const next = { ...prev };
      delete next[column.id];
      return next;
    });
  }

  async function runAI() {
    setBusy("ai");
    setNotice(null);
    try {
      const response = await api.classifyDatasetSemantics(datasetId);
      setData(response);
      setDrafts({});
      setNotice(response.notice);
    } catch (e) {
      setNotice(e instanceof ApiError ? e.friendlyMessage : "AI review could not be run.");
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    if (changed.length === 0) return;
    setBusy("save");
    setNotice(null);
    setRowErrors({});
    try {
      const response = await api.saveDatasetSemantics(datasetId, changed);
      setData(response);
      setDrafts({});
      setNotice("Saved. Analyses and dashboards now use your column roles.");
    } catch (e) {
      if (e instanceof ApiError && e.code === "SEMANTIC_OVERRIDE_INVALID") {
        const details = e.details as { errors?: { column_id: string; message: string }[] } | undefined;
        setRowErrors(Object.fromEntries((details?.errors ?? []).map((err) => [err.column_id, err.message])));
      }
      setNotice(e instanceof ApiError ? e.friendlyMessage : "Changes could not be saved.");
    } finally {
      setBusy(null);
    }
  }

  if (error) return <ErrorState description={error} />;
  if (!data) return <Skeleton className="h-64 w-full" />;

  const { summary } = data;
  const avg = summary.average_confidence;

  return (
    <section aria-labelledby="semantic-heading" className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 id="semantic-heading" className="text-section font-semibold tracking-[-0.02em]">
            Column meaning
          </h2>
          <p className="mt-1 text-xs leading-5 text-muted-foreground">
            Souly reads each column&apos;s values (patterns, ranges, uniqueness) to infer what it represents.
            AI review is optional and calibrated against that evidence. Nothing is applied until you accept
            or change it.
          </p>
        </div>
        {canEdit ? (
          <Button size="sm" variant="outline" onClick={() => void runAI()} disabled={busy !== null}>
            {busy === "ai" ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <Sparkles className="size-3.5" aria-hidden />}
            {data.ai_status === "applied" ? "Re-run AI review" : "Run AI review"}
          </Button>
        ) : null}
      </div>

      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7" aria-label="Detection summary">
        {[
          ["Measures", summary.measures.length],
          ["Dimensions", summary.dimensions.length],
          ["Time columns", summary.time_columns.length],
          ["Identifiers", summary.identifiers.length],
          ["Avg. confidence", avg === null ? "—" : `${Math.round(avg * 100)}%`],
          ["Needs review", summary.low_confidence_count],
          ["Personal data", summary.sensitive_columns.length],
        ].map(([label, value]) => (
          <div key={label} className="rounded-control border border-border bg-surface px-3 py-2">
            <dt className="text-[10px] font-semibold uppercase tracking-[0.08em] text-subtle-foreground">{label}</dt>
            <dd className="mt-0.5 text-base font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>

      {notice ? (
        <Alert tone={Object.keys(rowErrors).length ? "error" : data.ai_status === "unavailable" ? "warning" : "info"}>
          {notice}
        </Alert>
      ) : null}

      <div className="overflow-hidden rounded-panel border border-border bg-surface shadow-panel">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[920px] border-collapse text-xs">
            <caption className="sr-only">Detected meaning, confidence and role for each column</caption>
            <thead>
              <tr className="border-b border-border bg-surface-muted/60 text-left">
                {["Column", "Stored as", "Meaning", "Confidence", "Role", "Source", "Action"].map((heading) => (
                  <th
                    key={heading}
                    scope="col"
                    className="whitespace-nowrap px-3 py-2 text-[10px] font-semibold uppercase tracking-[0.08em] text-muted-foreground"
                  >
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.columns.map((column) => {
                const draft = drafts[column.id] ?? draftOf(column);
                const overridden = Boolean(draft.semantic_type || draft.role);
                const detection = column.detection;
                const needsReview = !overridden && detection.confidence < LOW_CONFIDENCE;
                const rowError = rowErrors[column.id];
                const aiDisagrees = column.ai && !column.ai.accepted && column.ai.semantic_type !== detection.semantic_type;
                return (
                  <tr key={column.id} className="border-b border-border/60 align-top last:border-0">
                    <th scope="row" className="px-3 py-2.5 text-left">
                      <span className="font-mono font-medium">{column.name}</span>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {column.sensitive ? (
                          <Badge variant="warning">
                            <ShieldAlert aria-hidden /> Personal data
                          </Badge>
                        ) : null}
                        {needsReview ? <Badge variant="outline">Needs review</Badge> : null}
                      </div>
                    </th>
                    <td className="whitespace-nowrap px-3 py-2.5 text-muted-foreground">{column.storage_type}</td>
                    <td className="min-w-[240px] px-3 py-2.5">
                      {canEdit ? (
                        <Select
                          aria-label={`Meaning of ${column.name}`}
                          value={draft.semantic_type ?? ""}
                          onChange={(e) =>
                            setDraft(column, { semantic_type: (e.target.value || null) as SemanticType | null })
                          }
                        >
                          <option value="">
                            Detected: {detection.label}
                          </option>
                          {(Object.keys(SEMANTIC_TYPE_LABELS) as SemanticType[]).map((type) => (
                            <option key={type} value={type}>
                              {SEMANTIC_TYPE_LABELS[type]}
                            </option>
                          ))}
                        </Select>
                      ) : (
                        <span className="font-medium">
                          {column.override_semantic_type
                            ? SEMANTIC_TYPE_LABELS[column.override_semantic_type]
                            : detection.label}
                        </span>
                      )}
                      <p className="mt-1 leading-5 text-muted-foreground">{detection.reason}</p>
                      {aiDisagrees ? (
                        <p className="mt-1 leading-5 text-subtle-foreground">
                          AI suggested {SEMANTIC_TYPE_LABELS[column.ai!.semantic_type as SemanticType] ?? column.ai!.semantic_type}
                          {column.ai!.rejected_reason ? ` — not applied: ${column.ai!.rejected_reason}` : ""}
                        </p>
                      ) : null}
                      {column.warnings.map((warning) => (
                        <p key={warning} className="mt-1 leading-5 text-warning">
                          {warning}
                        </p>
                      ))}
                      {rowError ? (
                        <p role="alert" className="mt-1 font-medium leading-5 text-destructive">
                          {rowError}
                        </p>
                      ) : null}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5">
                      {draft.semantic_type ? <span className="text-muted-foreground">Set by you</span> : <ConfidenceBar value={detection.confidence} />}
                    </td>
                    <td className="min-w-[150px] px-3 py-2.5">
                      {canEdit ? (
                        <Select
                          aria-label={`Analytical role of ${column.name}`}
                          value={draft.role ?? ""}
                          onChange={(e) => setDraft(column, { role: (e.target.value || null) as SemanticRole | null })}
                        >
                          <option value="">
                            Auto: {column.effective_role && !column.override_role ? ROLE_LABELS[column.effective_role] : "—"}
                          </option>
                          {(Object.keys(ROLE_LABELS) as SemanticRole[]).map((role) => (
                            <option key={role} value={role}>
                              {ROLE_LABELS[role]}
                            </option>
                          ))}
                        </Select>
                      ) : (
                        <span>{column.effective_role ? ROLE_LABELS[column.effective_role] : "—"}</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-muted-foreground">
                      {overridden ? "You" : sourceLabel(detection.source)}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5">
                      {canEdit ? (
                        overridden ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setDraft(column, { semantic_type: null, role: null })}
                            aria-label={`Reset ${column.name} to detection`}
                          >
                            <RotateCcw className="size-3.5" aria-hidden /> Reset
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={detection.semantic_type === "unknown"}
                            onClick={() =>
                              setDraft(column, {
                                semantic_type: detection.semantic_type,
                                role: detection.recommended_role,
                              })
                            }
                            aria-label={`Accept detected meaning for ${column.name}`}
                          >
                            <Check className="size-3.5" aria-hidden /> Accept
                          </Button>
                        )
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {canEdit ? (
        <div className="flex flex-wrap items-center justify-end gap-2">
          {changed.length > 0 ? (
            <Button variant="ghost" size="sm" onClick={() => { setDrafts({}); setRowErrors({}); }} disabled={busy !== null}>
              Discard
            </Button>
          ) : null}
          <Button size="sm" onClick={() => void save()} disabled={changed.length === 0 || busy !== null} loading={busy === "save"}>
            Save {changed.length > 0 ? `${changed.length} change${changed.length === 1 ? "" : "s"}` : "changes"}
          </Button>
        </div>
      ) : null}
    </section>
  );
}
