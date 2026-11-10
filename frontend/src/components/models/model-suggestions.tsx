"use client";

import * as React from "react";
import {
  ArrowRight,
  CalendarDays,
  Check,
  Hash,
  Loader2,
  Network,
  Pencil,
  Sparkles,
  Table2,
  Tag,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import type {
  ModelSuggestionEntry,
  ModelSuggestionType,
  RelationshipCardinality,
  TableRole,
} from "@/lib/types";

/**
 * AI modeling review components (Phase 23, spec §27/§28).
 *
 * UX principles: plain-language summaries first, technical details (the
 * backend's evidence list) behind "Why?". The rendered confidence is ALWAYS
 * the backend validation_score — the AI's own number is never shown alone.
 * Nothing is auto-applied: Apply requires an explicit confirmation dialog.
 */

const CARDINALITY_LABELS: Record<RelationshipCardinality, string> = {
  one_to_one: "One → One",
  one_to_many: "One → Many",
  many_to_one: "Many → One",
  many_to_many: "Many → Many",
};

const ROLE_LABELS: Record<TableRole, string> = {
  fact: "Events / Transactions",
  dimension: "Descriptive table",
  bridge: "Connector table",
  lookup: "Reference list",
  unknown: "Unclassified",
};

const MODEL_TYPE_LABELS: Record<string, string> = {
  star: "Star — one central events table",
  snowflake: "Snowflake — nested descriptive tables",
  galaxy: "Galaxy — several events tables sharing context",
  single_table: "Single table",
  unknown: "Unclassified",
};

export function ModelConfidenceBadge({ score }: { score: number | null }) {
  if (score === null) return null;
  const band =
    score >= 0.9
      ? { label: "High confidence", cls: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400" }
      : score >= 0.75
        ? { label: "Medium confidence", cls: "bg-amber-500/10 text-amber-700 dark:text-amber-400" }
        : { label: "Needs review", cls: "bg-surface-muted text-muted-foreground" };
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${band.cls}`}>
      {band.label} · {Math.round(score * 100)}%
    </span>
  );
}

export function TableRoleBadge({ role }: { role: TableRole | null }) {
  if (!role) return null;
  return (
    <span className="rounded-full bg-surface-muted px-2 py-0.5 text-xs text-muted-foreground">
      {ROLE_LABELS[role] ?? role}
    </span>
  );
}

function SuggestionShell({
  icon,
  title,
  subtitle,
  children,
  busy,
  onAccept,
  onReject,
  onEdit,
  editValue,
}: {
  icon: React.ReactNode;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  children?: React.ReactNode;
  busy: boolean;
  onAccept: () => void;
  onReject: () => void;
  onEdit?: (value: string) => void;
  editValue?: string;
}) {
  const [whyOpen, setWhyOpen] = React.useState(false);
  const [editing, setEditing] = React.useState(false);
  const [draft, setDraft] = React.useState("");
  return (
    <li className="rounded-xl border border-border bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-1.5 text-sm">
            {icon}
            {title}
          </p>
          {subtitle ? <p className="mt-1 text-xs text-muted-foreground">{subtitle}</p> : null}
          {children}
          <button
            type="button"
            className="mt-2 text-xs text-subtle-foreground underline-offset-2 hover:underline"
            onClick={() => setWhyOpen((v) => !v)}
          >
            {whyOpen ? "Hide details" : "Why?"}
          </button>
          {whyOpen ? (
            <div className="mt-1 text-xs text-muted-foreground">{children}</div>
          ) : null}
        </div>
        <div className="flex shrink-0 gap-2">
          {onEdit ? (
            <Button
              size="sm"
              variant="outline"
              aria-label="Edit suggestion"
              disabled={busy}
              onClick={() => {
                setDraft(editValue ?? "");
                setEditing((v) => !v);
              }}
            >
              <Pencil aria-hidden /> Edit
            </Button>
          ) : null}
          <Button size="sm" onClick={onAccept} disabled={busy}>
            {busy ? <Loader2 className="animate-spin" aria-hidden /> : <Check aria-hidden />}
            Accept
          </Button>
          <Button size="sm" variant="outline" onClick={onReject} disabled={busy}>
            <X aria-hidden /> Reject
          </Button>
        </div>
      </div>
      {editing && onEdit ? (
        <div className="mt-3 flex gap-2">
          <input
            className="w-full rounded-lg border border-border bg-surface p-2 text-sm"
            aria-label="Edited definition"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <Button
            size="sm"
            onClick={() => {
              onEdit(draft);
              setEditing(false);
            }}
            disabled={busy || !draft.trim()}
          >
            Save
          </Button>
        </div>
      ) : null}
    </li>
  );
}

function Evidence({ s }: { s: ModelSuggestionEntry }) {
  const lines: string[] = [];
  if (s.explanation) lines.push(s.explanation);
  if (typeof s.payload.evidence === "object" && s.payload.evidence !== null) {
    for (const e of s.payload.evidence as unknown[]) lines.push(String(e));
  }
  if (lines.length === 0) return null;
  return (
    <ul className="mt-2 space-y-0.5">
      {lines.map((l, i) => (
        <li key={i} className="flex items-start gap-1.5">
          <Check className="mt-0.5 size-3 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden />
          <span>{l}</span>
        </li>
      ))}
    </ul>
  );
}

export function SuggestionCard({
  suggestion,
  busy,
  onAccept,
  onReject,
  onEdit,
}: {
  suggestion: ModelSuggestionEntry;
  busy: boolean;
  onAccept: () => void;
  onReject: () => void;
  onEdit?: (payload: Record<string, unknown>) => void;
}) {
  const p = suggestion.payload as Record<string, unknown>;
  const str = (k: string) => (typeof p[k] === "string" ? (p[k] as string) : "");
  switch (suggestion.suggestion_type) {
    case "relationship": {
      const card = (p.cardinality as RelationshipCardinality) ?? "many_to_one";
      return (
        <SuggestionShell
          icon={<ArrowRight className="mt-0.5 size-3.5 shrink-0 text-subtle-foreground" aria-hidden />}
          title={
            <>
              <span className="font-medium">
                {str("source_table")}.{str("source_column")}
              </span>
              <ArrowRight className="size-3.5 text-subtle-foreground" aria-hidden />
              <span className="font-medium">
                {str("target_table")}.{str("target_column")}
              </span>
              <span className="rounded-full bg-surface-muted px-2 py-0.5 text-xs text-muted-foreground">
                {CARDINALITY_LABELS[card] ?? card}
              </span>
            </>
          }
          subtitle="Suggested relationship"
          busy={busy}
          onAccept={onAccept}
          onReject={onReject}
        >
          <ModelConfidenceBadge score={suggestion.validation_score} />
          <Evidence s={suggestion} />
        </SuggestionShell>
      );
    }
    case "measure": {
      const name = str("name");
      const expression = str("expression");
      return (
        <SuggestionShell
          icon={<Hash className="mt-0.5 size-3.5 shrink-0 text-subtle-foreground" aria-hidden />}
          title={
            <>
              <span className="font-medium">{name}</span>
              <code className="rounded bg-surface-muted px-1.5 py-0.5 text-xs">{expression}</code>
            </>
          }
          subtitle={`Suggested measure on ${str("table_name")}`}
          busy={busy}
          onAccept={onAccept}
          onReject={onReject}
          onEdit={onEdit ? (v) => onEdit({ ...p, name: v }) : undefined}
          editValue={name}
        >
          <ModelConfidenceBadge score={suggestion.validation_score} />
          <Evidence s={suggestion} />
        </SuggestionShell>
      );
    }
    case "dimension": {
      const name = str("name");
      const expression = str("expression");
      return (
        <SuggestionShell
          icon={<Tag className="mt-0.5 size-3.5 shrink-0 text-subtle-foreground" aria-hidden />}
          title={
            <>
              <span className="font-medium">{name}</span>
              <code className="rounded bg-surface-muted px-1.5 py-0.5 text-xs">{expression}</code>
            </>
          }
          subtitle={`Suggested dimension on ${str("table_name")}`}
          busy={busy}
          onAccept={onAccept}
          onReject={onReject}
          onEdit={onEdit ? (v) => onEdit({ ...p, name: v }) : undefined}
          editValue={name}
        >
          <ModelConfidenceBadge score={suggestion.validation_score} />
          <Evidence s={suggestion} />
        </SuggestionShell>
      );
    }
    case "table_role": {
      const role = (p.suggested_role as TableRole) ?? "unknown";
      return (
        <SuggestionShell
          icon={<Table2 className="mt-0.5 size-3.5 shrink-0 text-subtle-foreground" aria-hidden />}
          title={
            <>
              <span className="font-medium">{str("table_name")}</span>
              <TableRoleBadge role={role} />
            </>
          }
          subtitle="Suggested table role"
          busy={busy}
          onAccept={onAccept}
          onReject={onReject}
        >
          <ModelConfidenceBadge score={suggestion.validation_score} />
          <Evidence s={suggestion} />
        </SuggestionShell>
      );
    }
    case "semantic_type":
      return (
        <SuggestionShell
          icon={<Tag className="mt-0.5 size-3.5 shrink-0 text-subtle-foreground" aria-hidden />}
          title={
            <>
              <span className="font-medium">
                {str("table_name")}.{str("column")}
              </span>
              <span className="rounded-full bg-surface-muted px-2 py-0.5 text-xs text-muted-foreground">
                {str("semantic_type")}
              </span>
            </>
          }
          subtitle="Suggested meaning"
          busy={busy}
          onAccept={onAccept}
          onReject={onReject}
        >
          <ModelConfidenceBadge score={suggestion.validation_score} />
          <Evidence s={suggestion} />
        </SuggestionShell>
      );
    case "date_field":
      return (
        <SuggestionShell
          icon={<CalendarDays className="mt-0.5 size-3.5 shrink-0 text-subtle-foreground" aria-hidden />}
          title={
            <>
              <span className="font-medium">
                {str("table_name")}.{str("column")}
              </span>
              <span className="rounded-full bg-surface-muted px-2 py-0.5 text-xs text-muted-foreground">
                date field · year / quarter / month / week / day
              </span>
            </>
          }
          subtitle="Suggested date field"
          busy={busy}
          onAccept={onAccept}
          onReject={onReject}
        >
          <ModelConfidenceBadge score={suggestion.validation_score} />
          <Evidence s={suggestion} />
        </SuggestionShell>
      );
    case "model_type":
      return (
        <SuggestionShell
          icon={<Network className="mt-0.5 size-3.5 shrink-0 text-subtle-foreground" aria-hidden />}
          title={
            <>
              <span className="font-medium">
                {MODEL_TYPE_LABELS[str("suggested")] ?? str("suggested")}
              </span>
            </>
          }
          subtitle="Suggested model structure"
          busy={busy}
          onAccept={onAccept}
          onReject={onReject}
        >
          <ModelConfidenceBadge score={suggestion.validation_score} />
          <Evidence s={suggestion} />
        </SuggestionShell>
      );
    default:
      return null;
  }
}

export function AiModelingUnavailable() {
  return (
    <section
      aria-label="AI modeling unavailable"
      className="rounded-xl border border-border bg-surface p-5"
    >
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <Sparkles className="size-4" aria-hidden /> AI modeling suggestions
      </h2>
      <p className="mt-2 text-sm text-muted-foreground">
        AI modeling suggestions are unavailable because no AI provider is configured.
      </p>
      <p className="mt-1 text-sm text-muted-foreground">You can still build the model manually.</p>
    </section>
  );
}

export function ModelSuggestionsPanel({
  suggestions,
  busyId,
  onAccept,
  onReject,
  onEdit,
  applying,
  onApply,
  applySummary,
  runInfo,
}: {
  suggestions: ModelSuggestionEntry[];
  busyId: string | null;
  onAccept: (s: ModelSuggestionEntry) => void;
  onReject: (s: ModelSuggestionEntry) => void;
  onEdit?: (s: ModelSuggestionEntry, payload: Record<string, unknown>) => void;
  applying: boolean;
  onApply: () => void;
  applySummary: string | null;
  runInfo: string | null;
}) {
  const [confirmOpen, setConfirmOpen] = React.useState(false);
  const pending = suggestions.filter((s) => s.status === "pending" || s.status === "modified");
  const decided = suggestions.filter((s) => s.status === "accepted" || s.status === "rejected");
  const hasAccepted = suggestions.some((s) => s.status === "accepted" || s.status === "modified");
  if (suggestions.length === 0) {
    return (
      <section aria-label="AI suggestions" className="mt-6">
        <h2 className="text-sm font-semibold">AI suggestions</h2>
        <p className="mt-2 text-sm text-muted-foreground">
          No suggestions. You can still build the model manually.
        </p>
      </section>
    );
  }
  return (
    <section aria-label="AI suggestions" className="mt-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">AI suggestions</h2>
        {runInfo ? <span className="text-xs text-muted-foreground">{runInfo}</span> : null}
      </div>
      <ul className="mt-2 space-y-2">
        {pending.map((s) => (
          <SuggestionCard
            key={s.id}
            suggestion={s}
            busy={busyId === s.id}
            onAccept={() => onAccept(s)}
            onReject={() => onReject(s)}
            onEdit={onEdit ? (payload) => onEdit(s, payload) : undefined}
          />
        ))}
      </ul>
      {hasAccepted ? (
        <div className="mt-3">
          {confirmOpen ? (
            <div
              role="dialog"
              aria-label="Confirm apply"
              className="rounded-xl border border-border bg-surface p-4"
            >
              <p className="text-sm">
                Apply the accepted suggestions to the model? Only what you accepted becomes
                trusted metadata — rejected suggestions are never applied.
              </p>
              <div className="mt-3 flex gap-2">
                <Button
                  size="sm"
                  onClick={() => {
                    setConfirmOpen(false);
                    onApply();
                  }}
                  disabled={applying}
                >
                  {applying ? <Loader2 className="animate-spin" aria-hidden /> : null}
                  Apply model
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setConfirmOpen(false)}>
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <Button size="sm" onClick={() => setConfirmOpen(true)} disabled={applying}>
              Apply model
            </Button>
          )}
          {decided.length > 0 ? (
            <p className="mt-2 text-xs text-muted-foreground">
              {suggestions.filter((s) => s.status === "accepted").length} accepted ·{" "}
              {suggestions.filter((s) => s.status === "rejected").length} rejected ·{" "}
              {suggestions.filter((s) => s.status === "modified").length} edited
            </p>
          ) : null}
          {applySummary ? (
            <p role="status" className="mt-2 rounded-lg bg-emerald-500/10 p-2 text-xs text-emerald-700 dark:text-emerald-400">
              {applySummary}
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

export function suggestionTypeLabel(t: ModelSuggestionType): string {
  switch (t) {
    case "table_role":
      return "Table role";
    case "relationship":
      return "Relationship";
    case "measure":
      return "Measure";
    case "dimension":
      return "Dimension";
    case "semantic_type":
      return "Meaning";
    case "date_field":
      return "Date field";
    case "model_type":
      return "Model structure";
  }
}
