"use client";

import * as React from "react";
import { useParams, useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type {
  AnalysisResponse,
  DataModelDetail,
  DataModelGraph,
  DataRelationshipEntry,
  DetectionSuggestion,
  DerivedDatasetPreviewResponse,
  ModelDatasetSummary,
  ModelSuggestionEntry,
} from "@/lib/types";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AnalysisResultView } from "@/components/models/analysis-result-view";
import { ModelGraph } from "@/components/models/model-graph";
import {
  AiModelingUnavailable,
  ModelSuggestionsPanel,
} from "@/components/models/model-suggestions";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  Handshake,
  Loader2,
  MessageCircleQuestion,
  Plus,
  Sparkles,
  Table2,
  X,
} from "lucide-react";

/** UI labels use simple terminology (spec §2): no "fact/dimension" jargon. */
const CARDINALITY_LABELS: Record<string, string> = {
  one_to_one: "One → One",
  one_to_many: "One → Many",
  many_to_one: "Many → One",
  many_to_many: "Many → Many",
};

export default function DataModelDetailPage() {
  const params = useParams<{ modelId: string }>();
  const modelId = params.modelId;
  const router = useRouter();

  const [model, setModel] = React.useState<DataModelDetail | null>(null);
  const [graph, setGraph] = React.useState<DataModelGraph | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  const [detecting, setDetecting] = React.useState(false);
  const [suggestions, setSuggestions] = React.useState<DetectionSuggestion[] | null>(null);
  const [decidingId, setDecidingId] = React.useState<string | null>(null);

  const [builderOpen, setBuilderOpen] = React.useState(false);
  const [srcDs, setSrcDs] = React.useState("");
  const [srcCol, setSrcCol] = React.useState("");
  const [tgtDs, setTgtDs] = React.useState("");
  const [tgtCol, setTgtCol] = React.useState("");
  const [building, setBuilding] = React.useState(false);

  const [question, setQuestion] = React.useState("");
  const [asking, setAsking] = React.useState(false);
  const [analysis, setAnalysis] = React.useState<AnalysisResponse | null>(null);
  const [ambiguousOptions, setAmbiguousOptions] = React.useState<string[][] | null>(null);

  const [derivedOpen, setDerivedOpen] = React.useState(false);
  const [derivedName, setDerivedName] = React.useState("");
  const [preview, setPreview] = React.useState<DerivedDatasetPreviewResponse | null>(null);
  const [deriving, setDeriving] = React.useState(false);

  // Phase 23: AI modeling suggestions (accept/reject/edit -> apply).
  const [aiSuggestions, setAiSuggestions] = React.useState<ModelSuggestionEntry[] | null>(null);
  const [aiBusyId, setAiBusyId] = React.useState<string | null>(null);
  const [aiSuggesting, setAiSuggesting] = React.useState(false);
  const [aiApplying, setAiApplying] = React.useState(false);
  const [aiApplySummary, setAiApplySummary] = React.useState<string | null>(null);
  const [aiUnavailable, setAiUnavailable] = React.useState(false);

  const reload = React.useCallback(async () => {
    try {
      const detail = await api.getDataModel(modelId);
      setModel(detail);
      const g = await api.getDataModelGraph(modelId);
      setGraph(g);
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The model couldn't be loaded.");
    }
  }, [modelId]);

  React.useEffect(() => {
    void reload();
  }, [reload]);

  const datasets: ModelDatasetSummary[] = React.useMemo(
    () => model?.dataset_summaries ?? [],
    [model],
  );
  const dsById = React.useMemo(
    () => new Map(datasets.map((d) => [d.dataset_id, d])),
    [datasets],
  );

  async function handleDetect() {
    setDetecting(true);
    setError(null);
    try {
      const res = await api.detectRelationships(modelId);
      setSuggestions(res.suggestions);
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "Detection failed.");
    } finally {
      setDetecting(false);
    }
  }

  async function handleAiSuggest() {
    setAiSuggesting(true);
    setError(null);
    setAiApplySummary(null);
    try {
      const res = await api.suggestModel(modelId);
      setAiSuggestions(res.suggestions);
      if (res.created === 0) {
        setError("The AI did not find anything to suggest for this model.");
      }
    } catch (e) {
      if (e instanceof ApiError && e.code === "AI_NOT_CONFIGURED") {
        setAiUnavailable(true);
      } else {
        setError(e instanceof ApiError ? e.friendlyMessage : "AI modeling failed.");
      }
    } finally {
      setAiSuggesting(false);
    }
  }

  async function handleAiAccept(s: ModelSuggestionEntry) {
    setAiBusyId(s.id);
    setError(null);
    try {
      const updated = await api.acceptModelSuggestion(modelId, s.id);
      setAiSuggestions((prev) =>
        (prev ?? []).map((x) => (x.id === s.id ? updated : x)),
      );
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The suggestion couldn't be accepted.");
    } finally {
      setAiBusyId(null);
    }
  }

  async function handleAiReject(s: ModelSuggestionEntry) {
    setAiBusyId(s.id);
    setError(null);
    try {
      const updated = await api.rejectModelSuggestion(modelId, s.id);
      setAiSuggestions((prev) =>
        (prev ?? []).map((x) => (x.id === s.id ? updated : x)),
      );
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The suggestion couldn't be rejected.");
    } finally {
      setAiBusyId(null);
    }
  }

  async function handleAiEdit(s: ModelSuggestionEntry, payload: Record<string, unknown>) {
    setAiBusyId(s.id);
    setError(null);
    try {
      const updated = await api.editModelSuggestion(modelId, s.id, payload);
      setAiSuggestions((prev) =>
        (prev ?? []).map((x) => (x.id === s.id ? updated : x)),
      );
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The edit was rejected by the server.");
    } finally {
      setAiBusyId(null);
    }
  }

  async function handleAiApply() {
    if (!aiSuggestions?.some((s) => s.status === "accepted" || s.status === "modified")) return;
    setAiApplying(true);
    setError(null);
    try {
      const res = await api.applyModel(modelId);
      setAiApplySummary(
        `Applied: ${res.applied_relationships} relationships, ${res.applied_table_roles} table roles, ` +
          `${res.applied_measures} measures, ${res.applied_dimensions} dimensions` +
          (res.skipped.length > 0 ? ` · ${res.skipped.length} skipped` : ""),
      );
      setAiSuggestions((prev) => (prev ?? []).filter((s) => s.status === "pending"));
      await reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The model couldn't be applied.");
    } finally {
      setAiApplying(false);
    }
  }

  async function acceptSuggestion(s: DetectionSuggestion) {
    setDecidingId(`${s.source_dataset_id}:${s.source_column}`);
    try {
      const rel = await api.createRelationship(modelId, {
        source_dataset_id: s.source_dataset_id,
        source_column_name: s.source_column,
        target_dataset_id: s.target_dataset_id,
        target_column_name: s.target_column,
        relationship_type: s.relationship_type,
        join_type: s.join_type,
      });
      await api.updateRelationship(modelId, rel.id, { status: "accepted" });
      setSuggestions((prev) =>
        (prev ?? []).filter(
          (p) => !(p.source_dataset_id === s.source_dataset_id && p.source_column === s.source_column),
        ),
      );
      await reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The relationship couldn't be accepted.");
    } finally {
      setDecidingId(null);
    }
  }

  async function rejectSuggestion(s: DetectionSuggestion) {
    setDecidingId(`${s.source_dataset_id}:${s.source_column}`);
    try {
      await api.updateRelationship(modelId, s.source_dataset_id, { status: "rejected" });
    } catch {
      // Suggestion may not exist as a stored relationship yet — dropping it
      // from the local list is the correct UX outcome for "Reject".
    } finally {
      setSuggestions((prev) =>
        (prev ?? []).filter(
          (p) => !(p.source_dataset_id === s.source_dataset_id && p.source_column === s.source_column),
        ),
      );
      setDecidingId(null);
    }
  }

  async function removeRelationship(rel: DataRelationshipEntry) {
    try {
      await api.deleteRelationship(modelId, rel.id);
      await reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The relationship couldn't be removed.");
    }
  }

  async function handleBuildRelationship() {
    if (!srcDs || !tgtDs || building) return;
    setBuilding(true);
    setError(null);
    try {
      const rel = await api.createRelationship(modelId, {
        source_dataset_id: srcDs,
        source_column_name: srcCol,
        target_dataset_id: tgtDs,
        target_column_name: tgtCol,
        join_type: "left",
      });
      await api.updateRelationship(modelId, rel.id, { status: "accepted" });
      setBuilderOpen(false);
      setSrcDs("");
      setSrcCol("");
      setTgtDs("");
      setTgtCol("");
      await reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The relationship was rejected by the server.");
    } finally {
      setBuilding(false);
    }
  }

  async function handleAsk(q: string) {
    if (!q.trim() || asking) return;
    setAsking(true);
    setError(null);
    setAmbiguousOptions(null);
    try {
      const res = await api.analyzeModel(modelId, q);
      setAnalysis(res);
    } catch (e) {
      if (e instanceof ApiError && e.code === "AMBIGUOUS_JOIN_PATH") {
        const options = (e.details as { options?: string[][] } | undefined)?.options ?? [];
        setAmbiguousOptions(options);
      } else {
        setError(e instanceof ApiError ? e.friendlyMessage : "The analysis failed.");
      }
    } finally {
      setAsking(false);
    }
  }

  async function handlePreview() {
    if (!model) return;
    setError(null);
    try {
      const res = await api.previewDerivedDataset(modelId, {
        name: derivedName.trim() || "Derived dataset",
        tables: datasets.map((d) => d.dataset_id),
      });
      setPreview(res);
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The preview failed.");
    }
  }

  async function handleCreateDerived() {
    if (!model || deriving) return;
    setDeriving(true);
    setError(null);
    try {
      const res = await api.createDerivedDataset(modelId, {
        name: derivedName.trim() || "Derived dataset",
        tables: datasets.map((d) => d.dataset_id),
      });
      router.push(`/datasets/${res.dataset.id}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The derived dataset couldn't be created.");
      setDeriving(false);
    }
  }

  if (error && !model) {
    return (
      <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10">
        <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </p>
      </div>
    );
  }

  if (!model || !graph) {
    return (
      <div className="mx-auto w-full max-w-6xl space-y-4 px-5 py-8 sm:px-6 lg:px-10">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }

  const activeSuggestions = suggestions ?? [];
  const allRelationships = model.relationships;

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="mb-2 text-[11px] font-medium uppercase tracking-[0.12em] text-subtle-foreground">
            Data model
          </p>
          <h1 className="text-page font-semibold tracking-[-0.035em]">{model.name}</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {datasets.length} {datasets.length === 1 ? "table" : "tables"} ·{" "}
            {allRelationships.filter((r) => r.status !== "rejected").length}{" "}
            {allRelationships.length === 1 ? "relationship" : "relationships"}
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={handleDetect} disabled={detecting}>
            {detecting ? <Loader2 className="animate-spin" aria-hidden /> : <Handshake aria-hidden />}
            Detect relationships
          </Button>
          <Button variant="outline" onClick={handleAiSuggest} disabled={aiSuggesting}>
            {aiSuggesting ? <Loader2 className="animate-spin" aria-hidden /> : <Sparkles aria-hidden />}
            Suggest model with AI
          </Button>
          <Button variant="outline" onClick={() => setBuilderOpen((v) => !v)}>
            <Plus aria-hidden />
            Add relationship
          </Button>
          <Button onClick={() => setDerivedOpen((v) => !v)}>Create derived dataset</Button>
        </div>
      </div>

      {error ? (
        <p role="alert" className="mt-4 rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </p>
      ) : null}

      {builderOpen ? (
        <section aria-label="Create relationship" className="mt-4 rounded-xl border border-border bg-surface p-5">
          <h2 className="text-sm font-semibold">Create relationship</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <div>
              <label className="text-xs font-medium text-muted-foreground" htmlFor="rel-from-table">
                From table
              </label>
              <select
                id="rel-from-table"
                className="mt-1 w-full rounded-lg border border-border bg-surface p-2 text-sm"
                value={srcDs}
                onChange={(e) => {
                  setSrcDs(e.target.value);
                  setSrcCol("");
                }}
              >
                <option value="">Select…</option>
                {datasets.map((d) => (
                  <option key={d.dataset_id} value={d.dataset_id}>
                    {d.name}
                  </option>
                ))}
              </select>
              <label className="mt-2 block text-xs font-medium text-muted-foreground" htmlFor="rel-from-col">
                From column
              </label>
              <select
                id="rel-from-col"
                className="mt-1 w-full rounded-lg border border-border bg-surface p-2 text-sm"
                value={srcCol}
                onChange={(e) => setSrcCol(e.target.value)}
                disabled={!srcDs}
              >
                <option value="">Select…</option>
                {(dsById.get(srcDs)?.columns ?? []).map((c) => (
                  <option key={c.column_name} value={c.column_name}>
                    {c.column_name} ({c.detected_type})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="text-xs font-medium text-muted-foreground" htmlFor="rel-to-table">
                To table
              </label>
              <select
                id="rel-to-table"
                className="mt-1 w-full rounded-lg border border-border bg-surface p-2 text-sm"
                value={tgtDs}
                onChange={(e) => {
                  setTgtDs(e.target.value);
                  setTgtCol("");
                }}
              >
                <option value="">Select…</option>
                {datasets.map((d) => (
                  <option key={d.dataset_id} value={d.dataset_id}>
                    {d.name}
                  </option>
                ))}
              </select>
              <label className="mt-2 block text-xs font-medium text-muted-foreground" htmlFor="rel-to-col">
                To column
              </label>
              <select
                id="rel-to-col"
                className="mt-1 w-full rounded-lg border border-border bg-surface p-2 text-sm"
                value={tgtCol}
                onChange={(e) => setTgtCol(e.target.value)}
                disabled={!tgtDs}
              >
                <option value="">Select…</option>
                {(dsById.get(tgtDs)?.columns ?? []).map((c) => (
                  <option key={c.column_name} value={c.column_name}>
                    {c.column_name} ({c.detected_type})
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="mt-4 flex gap-2">
            <Button onClick={handleBuildRelationship} disabled={!srcDs || !srcCol || !tgtDs || !tgtCol || building}>
              {building ? <Loader2 className="animate-spin" aria-hidden /> : null}
              Create relationship
            </Button>
            <Button variant="ghost" onClick={() => setBuilderOpen(false)}>
              Cancel
            </Button>
          </div>
        </section>
      ) : null}

      {derivedOpen ? (
        <section aria-label="Create derived dataset" className="mt-4 rounded-xl border border-border bg-surface p-5">
          <h2 className="text-sm font-semibold">Create derived dataset</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Physically combine the model&apos;s tables into one new dataset using the accepted
            relationships. The original tables stay untouched.
          </p>
          <div className="mt-3 flex max-w-md gap-2">
            <Input
              value={derivedName}
              onChange={(e) => setDerivedName(e.target.value)}
              placeholder="Customer Sales Analysis"
              aria-label="Derived dataset name"
            />
            <Button variant="outline" onClick={handlePreview} disabled={deriving}>
              Preview
            </Button>
          </div>
          {preview ? (
            <div className="mt-3">
              {preview.warnings.length > 0 ? (
                <ul className="mb-3 space-y-1">
                  {preview.warnings.map((w) => (
                    <li key={w} className="flex items-start gap-2 rounded-lg bg-amber-500/10 p-2 text-xs text-amber-700 dark:text-amber-400">
                      <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                      <span>{w}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
              <p className="text-xs text-muted-foreground">
                Join plan: {preview.join_plan.join(" , ")} · showing {preview.row_count} rows
              </p>
              <div className="mt-2 max-h-48 overflow-auto rounded-lg border border-border">
                <table className="w-full text-xs">
                  <thead className="bg-surface-muted">
                    <tr>
                      {preview.columns.map((c) => (
                        <th key={c} className="px-2 py-1.5 text-left font-medium">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.slice(0, 10).map((row, i) => (
                      <tr key={i} className="border-t border-border">
                        {row.map((v, j) => (
                          <td key={j} className="px-2 py-1.5">
                            {v === null ? "—" : String(v)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
          <div className="mt-4 flex gap-2">
            <Button onClick={handleCreateDerived} disabled={deriving}>
              {deriving ? <Loader2 className="animate-spin" aria-hidden /> : null}
              Save as dataset
            </Button>
            <Button variant="ghost" onClick={() => setDerivedOpen(false)}>
              Cancel
            </Button>
          </div>
        </section>
      ) : null}

      {suggestions !== null ? (
        <section aria-label="Suggested relationships" className="mt-6">
          <h2 className="text-sm font-semibold">Suggested relationships</h2>
          {activeSuggestions.length === 0 ? (
            <p className="mt-2 text-sm text-muted-foreground">
              No further suggestions. You can still create relationships manually.
            </p>
          ) : (
            <ul className="mt-2 space-y-2">
              {activeSuggestions.map((s) => (
                <SuggestionCard
                  key={`${s.source_dataset_id}:${s.source_column}:${s.target_column}`}
                  suggestion={s}
                  busy={decidingId === `${s.source_dataset_id}:${s.source_column}`}
                  onAccept={() => acceptSuggestion(s)}
                  onReject={() => rejectSuggestion(s)}
                />
              ))}
            </ul>
          )}
        </section>
      ) : null}

      {aiUnavailable ? (
        <div className="mt-6">
          <AiModelingUnavailable />
        </div>
      ) : aiSuggestions !== null ? (
        <ModelSuggestionsPanel
          suggestions={aiSuggestions}
          busyId={aiBusyId}
          onAccept={(s) => void handleAiAccept(s)}
          onReject={(s) => void handleAiReject(s)}
          onEdit={(s, payload) => void handleAiEdit(s, payload)}
          applying={aiApplying}
          onApply={() => void handleAiApply()}
          applySummary={null}
          runInfo={null}
        />
      ) : null}
      {aiApplySummary ? (
        <p
          role="status"
          className="mt-3 rounded-lg bg-emerald-500/10 p-3 text-sm text-emerald-700 dark:text-emerald-400"
        >
          {aiApplySummary}
        </p>
      ) : null}

      <section aria-label="Model graph" className="mt-6">
        <ModelGraph graph={graph} />
      </section>

      {allRelationships.length > 0 ? (
        <section aria-label="Relationships" className="mt-6">
          <h2 className="text-sm font-semibold">Relationships</h2>
          <ul className="mt-2 space-y-2">
            {allRelationships.map((rel) => (
              <li
                key={rel.id}
                className="flex items-center justify-between gap-3 rounded-xl border border-border bg-surface px-4 py-3 text-sm"
              >
                <span className="flex min-w-0 flex-wrap items-center gap-1.5">
                  <Table2 className="size-3.5 shrink-0 text-subtle-foreground" aria-hidden />
                  <span className="font-medium">
                    {dsById.get(rel.source_dataset_id)?.name ?? "?"}.{rel.source_column_name}
                  </span>
                  <ArrowRight className="size-3.5 text-subtle-foreground" aria-hidden />
                  <span className="font-medium">
                    {dsById.get(rel.target_dataset_id)?.name ?? "?"}.{rel.target_column_name}
                  </span>
                  <span className="rounded-full bg-surface-muted px-2 py-0.5 text-xs text-muted-foreground">
                    {CARDINALITY_LABELS[rel.relationship_type ?? ""] ?? "—"} · {rel.join_type.toUpperCase()} JOIN
                  </span>
                  <span className="rounded-full bg-surface-muted px-2 py-0.5 text-xs text-muted-foreground">
                    {rel.status === "manual" ? "created manually" : rel.status}
                  </span>
                </span>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Remove relationship"
                  onClick={() => removeRelationship(rel)}
                >
                  <X aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        </section>
      ) : (
        <p className="mt-4 text-sm text-muted-foreground">
          No relationships yet — detect them or add one manually. Cross-table questions need at
          least one accepted relationship.
        </p>
      )}

      <section aria-label="Analyze model" className="mt-8 rounded-xl border border-border bg-surface p-5">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <MessageCircleQuestion className="size-4" aria-hidden />
          Ask a question about your model
        </h2>
        <form
          className="mt-3 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void handleAsk(question);
          }}
        >
          <Input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder='e.g. "What was revenue by customer region?"'
          />
          <Button type="submit" disabled={asking || !question.trim()}>
            {asking ? <Loader2 className="animate-spin" aria-hidden /> : null}
            Ask
          </Button>
        </form>
        {ambiguousOptions ? (
          <div className="mt-3 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
            <p className="font-medium text-amber-700 dark:text-amber-400">
              There are multiple ways to connect these tables — which should be used?
            </p>
            <ul className="mt-2 space-y-1">
              {ambiguousOptions.map((opt, i) => (
                <li key={i} className="text-muted-foreground">
                  {opt.join(" , ")}
                </li>
              ))}
            </ul>
            <p className="mt-2 text-xs text-muted-foreground">
              Reject one of the duplicate relationships above and ask again.
            </p>
          </div>
        ) : null}
        {analysis ? (
          <div className="mt-4">
            <AnalysisResultView analysis={analysis} />
          </div>
        ) : null}
      </section>
    </div>
  );
}

function SuggestionCard({
  suggestion,
  busy,
  onAccept,
  onReject,
}: {
  suggestion: DetectionSuggestion;
  busy: boolean;
  onAccept: () => void;
  onReject: () => void;
}) {
  return (
    <li className="rounded-xl border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-sm">
            <span className="font-medium">
              {suggestion.source_table}.{suggestion.source_column}
            </span>
            <ArrowRight className="size-3.5 text-subtle-foreground" aria-hidden />
            <span className="font-medium">
              {suggestion.target_table}.{suggestion.target_column}
            </span>
            <span className="rounded-full bg-surface-muted px-2 py-0.5 text-xs text-muted-foreground">
              {CARDINALITY_LABELS[suggestion.relationship_type]}
            </span>
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            Confidence {Math.round(suggestion.confidence * 100)}% — a hint, not a guarantee.
          </p>
          <ul className="mt-2 space-y-0.5" aria-label="Why this suggestion">
            {suggestion.reasons.map((r) => (
              <li key={r} className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Check className="size-3 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden />
                {r}
              </li>
            ))}
          </ul>
        </div>
        <div className="flex gap-2">
          <Button size="sm" onClick={onAccept} disabled={busy}>
            Accept
          </Button>
          <Button size="sm" variant="outline" onClick={onReject} disabled={busy}>
            Reject
          </Button>
        </div>
      </div>
    </li>
  );
}
