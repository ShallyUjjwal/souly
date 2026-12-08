"use client";

import * as React from "react";
import {
  AlertTriangle,
  BadgeCheck,
  Check,
  FileSearch,
  ListOrdered,
  Loader2,
  MessageSquareText,
  Send,
  Sparkles,
  Wand2,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import type {
  NarrativeClaim,
  ReportAIActionEntry,
  ReportDetail,
} from "@/lib/types";

/**
 * AI Report Assistant (Phase 24, spec §4/§7/§20/§24/§25).
 *
 * Suggestion-first: every action lands as a reviewable suggestion — the report
 * is only mutated by an explicit Apply, which the backend executes through the
 * existing report services. Claim badges show the backend's verification
 * status; unsupported AI statements are never presented as verified facts.
 * With no AI provider configured the panel degrades gracefully and manual
 * editing continues to work.
 */

const QUICK_ACTIONS: {
  key: string;
  label: string;
  description: string;
}[] = [
  { key: "executive-summary", label: "Create executive summary", description: "Grounded in verified analyses" },
  { key: "restructure", label: "Improve report structure", description: "Reorder and rename existing sections" },
  { key: "rewrite-simple", label: "Simplify language", description: "Plain, non-specialist wording" },
  { key: "rewrite-concise", label: "Make more concise", description: "Same meaning, fewer words" },
  { key: "missing-analysis", label: "Find missing analysis", description: "Useful additions, no invented results" },
  { key: "conclusion", label: "Generate conclusion", description: "Summarizes verified findings only" },
  { key: "check", label: "Check report", description: "Evidence, structure, readability" },
];

const AUDIENCES = ["executive", "business", "technical", "simple", "concise"] as const;

const CLAIM_STYLES: Record<string, string> = {
  verified: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  supported: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
  narrative: "bg-surface-muted text-muted-foreground",
  unsupported: "bg-destructive/10 text-destructive",
};

export function AIReportAssistant({
  report,
  open,
  onClose,
  onReportUpdated,
  onNotify,
  onOpenRefresh,
}: {
  report: ReportDetail;
  open: boolean;
  onClose: () => void;
  onReportUpdated: (report: ReportDetail) => void;
  onNotify: (message: string) => void;
  onOpenRefresh?: () => void;
}) {
  const [action, setAction] = React.useState<ReportAIActionEntry | null>(null);
  const [busy, setBusy] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [unavailable, setUnavailable] = React.useState(false);
  const [audience, setAudience] = React.useState<(typeof AUDIENCES)[number]>("business");
  const [request, setRequest] = React.useState("");
  const [sourcesOpen, setSourcesOpen] = React.useState(false);

  React.useEffect(() => {
    if (!open) {
      setAction(null);
      setError(null);
      setUnavailable(false);
    }
  }, [open]);

  if (!open) return null;

  async function run(key: string, fn: () => Promise<ReportAIActionEntry>) {
    setBusy(key);
    setError(null);
    try {
      setAction(await fn());
    } catch (e) {
      if (e instanceof ApiError && e.code === "AI_NOT_CONFIGURED") {
        setUnavailable(true);
      } else {
        setError(e instanceof ApiError ? e.friendlyMessage : "The AI assistant is unavailable.");
      }
    } finally {
      setBusy(null);
    }
  }

  async function handleApply(entry: ReportAIActionEntry) {
    setBusy(`apply-${entry.id}`);
    setError(null);
    try {
      const res = await api.applyReportAIAction(report.id, entry.id);
      onReportUpdated(res.report);
      setAction({ ...entry, status: "applied" });
      onNotify("AI suggestion applied to the report.");
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The suggestion couldn't be applied.");
    } finally {
      setBusy(null);
    }
  }

  async function handleDismiss(entry: ReportAIActionEntry) {
    setBusy(`dismiss-${entry.id}`);
    setError(null);
    try {
      setAction(await api.dismissReportAIAction(report.id, entry.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The suggestion couldn't be dismissed.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <aside
      aria-label="AI Report Assistant"
      className="fixed inset-y-0 right-0 z-40 w-full max-w-md overflow-y-auto border-l border-border bg-surface p-5 shadow-xl"
    >
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Sparkles className="size-4" aria-hidden /> AI Report Assistant
        </h2>
        <Button variant="ghost" size="icon" aria-label="Close assistant" onClick={onClose}>
          <X aria-hidden />
        </Button>
      </div>

      {unavailable ? (
        <div role="status" className="mt-4 rounded-lg border border-border bg-surface-muted p-3 text-sm">
          <p className="font-medium">AI report assistance is unavailable because no AI provider is configured.</p>
          <p className="mt-1 text-muted-foreground">You can continue editing the report manually.</p>
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="mt-4 rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </p>
      ) : null}

      <section aria-label="AI actions" className="mt-4">
        <p className="text-xs font-medium text-muted-foreground">What would you like to do?</p>
        <ul className="mt-2 space-y-1.5">
          {QUICK_ACTIONS.map((a) => (
            <li key={a.key}>
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => {
                  if (a.key === "executive-summary") void run(a.key, () => api.aiExecutiveSummary(report.id));
                  else if (a.key === "restructure") void run(a.key, () => api.aiRestructureReport(report.id));
                  else if (a.key === "rewrite-simple")
                    void run(a.key, () => api.aiRewriteReport(report.id, "simple"));
                  else if (a.key === "rewrite-concise")
                    void run(a.key, () => api.aiRewriteReport(report.id, "concise"));
                  else if (a.key === "missing-analysis") void run(a.key, () => api.aiMissingAnalysis(report.id));
                  else if (a.key === "conclusion") void run(a.key, () => api.aiConclusion(report.id));
                  else if (a.key === "check") void run(a.key, () => api.aiCheckReport(report.id));
                }}
                className="w-full rounded-lg border border-border bg-surface px-3 py-2 text-left text-sm hover:bg-surface-muted disabled:opacity-50"
              >
                <span className="flex items-center gap-2 font-medium">
                  {busy === a.key ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <Wand2 className="size-3.5" aria-hidden />}
                  {a.label}
                </span>
                <span className="mt-0.5 block text-xs text-muted-foreground">{a.description}</span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section aria-label="Rewrite audience" className="mt-4">
        <p className="text-xs font-medium text-muted-foreground">Rewrite for</p>
        <div className="mt-1.5 flex flex-wrap gap-1.5">
          {AUDIENCES.map((aud) => (
            <button
              key={aud}
              type="button"
              aria-pressed={audience === aud}
              onClick={() => setAudience(aud)}
              className={`rounded-full border px-2.5 py-1 text-xs capitalize ${
                audience === aud ? "border-primary bg-primary/10 font-medium" : "border-border text-muted-foreground"
              }`}
            >
              {aud}
            </button>
          ))}
        </div>
        <Button
          size="sm"
          variant="outline"
          className="mt-2"
          disabled={busy !== null}
          onClick={() => void run("rewrite", () => api.aiRewriteReport(report.id, audience))}
        >
          {busy === "rewrite" ? <Loader2 className="animate-spin" aria-hidden /> : <MessageSquareText aria-hidden />}
          Rewrite report text ({audience})
        </Button>
      </section>

      <form
        aria-label="Ask the assistant"
        className="mt-5"
        onSubmit={(e) => {
          e.preventDefault();
          const text = request.trim();
          if (!text || busy) return;
          void run("assistant", () => api.aiAnalyzeReport(report.id, text));
        }}
      >
        <label htmlFor="ai-ask" className="text-xs font-medium text-muted-foreground">
          Ask Souly…
        </label>
        <div className="mt-1 flex gap-2">
          <input
            id="ai-ask"
            value={request}
            onChange={(e) => setRequest(e.target.value)}
            placeholder='e.g. "Make this report suitable for a management meeting"'
            className="w-full rounded-lg border border-border bg-surface p-2 text-sm"
          />
          <Button type="submit" size="icon" aria-label="Send request" disabled={busy !== null || !request.trim()}>
            {busy === "assistant" ? <Loader2 className="animate-spin" aria-hidden /> : <Send aria-hidden />}
          </Button>
        </div>
      </form>

      {action ? <SuggestionView entry={action} busy={busy} onApply={handleApply} onDismiss={handleDismiss} onOpenRefresh={onOpenRefresh} /> : null}
    </aside>
  );

  // ---------------------------------------------------------------- pieces

  function ClaimBadges({ claims }: { claims: NarrativeClaim[] }) {
    return (
      <ul className="mt-2 space-y-1" aria-label="Claim verification">
        {claims
          .filter((c) => c.text !== "source_analysis_ids")
          .map((c, i) => (
            <li key={i} className="flex items-start gap-1.5 text-xs">
              <span className={`mt-0.5 rounded-full px-1.5 py-0.5 font-medium ${CLAIM_STYLES[c.status] ?? CLAIM_STYLES.narrative}`}>
                {c.status === "verified" ? "verified" : c.status}
              </span>
              <span className="text-muted-foreground">{c.text}</span>
            </li>
          ))}
      </ul>
    );
  }

  function SourceIndicator({ entry }: { entry: ReportAIActionEntry }) {
    const ids = (entry.proposed_changes?.source_analysis_ids as string[] | undefined) ?? [];
    if (ids.length === 0) return null;
    const blocks = report.blocks.filter((b) => b.analysis_id && ids.includes(b.analysis_id));
    return (
      <div className="mt-2">
        <button
          type="button"
          className="text-xs text-subtle-foreground underline-offset-2 hover:underline"
          onClick={() => setSourcesOpen((v) => !v)}
        >
          <BadgeCheck className="mr-1 inline size-3.5" aria-hidden />
          Based on {ids.length} verified {ids.length === 1 ? "analysis" : "analyses"}
        </button>
        {sourcesOpen ? (
          <ul className="mt-1 space-y-0.5 text-xs text-muted-foreground">
            {(blocks.length > 0 ? blocks.map((b) => b.title || b.block_type) : ids.map((i) => i.slice(0, 8))).map((label, i) => (
              <li key={i}>• {label}</li>
            ))}
          </ul>
        ) : null}
      </div>
    );
  }

  function SuggestionView({
    entry,
    busy,
    onApply,
    onDismiss,
    onOpenRefresh,
  }: {
    entry: ReportAIActionEntry;
    busy: string | null;
    onApply: (entry: ReportAIActionEntry) => void;
    onDismiss: (entry: ReportAIActionEntry) => void;
    onOpenRefresh?: () => void;
  }) {
    const r = entry.result;
    const decided = entry.status !== "suggested";
    // The backend refuses these applies (AI_ACTION_UNSUPPORTED_CLAIMS); the
    // panel says why up front instead of offering a button that will fail.
    const isRewrite = Array.isArray(r.changes);
    const blockedReason = isRewrite
      ? r.changes!.some((c) => c.numbers_preserved === false)
        ? "This rewrite changes numbers from the original text, so it can't be applied. Dismiss it or ask again."
        : null
      : r.claims?.some((c) => c.status === "unsupported")
        ? "This suggestion contains statements Souly couldn't verify, so it can't be applied. Edit the report text yourself, or ask again."
        : null;
    return (
      <section aria-label="AI suggestion" className="mt-5 rounded-xl border border-border bg-surface-muted/40 p-4">
        <div className="flex items-center justify-between">
          <h3 className="flex items-center gap-1.5 text-sm font-semibold">
            <FileSearch className="size-4" aria-hidden />
            {LABELS[entry.action_type] ?? "Suggestion"}
          </h3>
          <span className="rounded-full bg-surface-muted px-2 py-0.5 text-xs capitalize text-muted-foreground">
            {entry.status}
          </span>
        </div>
        {entry.reason ? <p className="mt-1 text-xs text-muted-foreground">{entry.reason}</p> : null}

        {/* Unsupported-claim guardrail (spec §10): shown, never hidden. */}
        {r.claims?.some((c) => c.status === "unsupported") ? (
          <p role="alert" className="mt-2 rounded-lg bg-amber-500/10 p-2 text-xs text-amber-700 dark:text-amber-400">
            Souly could not verify some statements against the report&apos;s data. Unsupported claims are flagged
            below.
          </p>
        ) : null}

        {entry.action_type === "check" ? (
          <CheckView entry={entry} onOpenRefresh={onOpenRefresh} />
        ) : r.kind === "restructure" || entry.action_type === "restructure" ? (
          <RestructureView entry={entry} />
        ) : r.changes ? (
          <RewriteView entry={entry} />
        ) : r.suggestions ? (
          <SuggestionsView entry={entry} />
        ) : r.text ? (
          <>
            <p className="mt-2 whitespace-pre-wrap rounded-lg border border-border bg-surface p-3 text-sm">{r.text}</p>
            <ClaimBadges claims={r.claims ?? []} />
            <SourceIndicator entry={entry} />
          </>
        ) : null}

        {!decided && blockedReason ? (
          <p className="mt-3 text-xs text-muted-foreground">{blockedReason}</p>
        ) : null}
        {!decided ? (
          <div className="mt-3 flex gap-2">
            <Button size="sm" onClick={() => onApply(entry)} disabled={busy !== null || blockedReason !== null}>
              {busy === `apply-${entry.id}` ? <Loader2 className="animate-spin" aria-hidden /> : <Check aria-hidden />}
              Apply
            </Button>
            <Button size="sm" variant="outline" onClick={() => onDismiss(entry)} disabled={busy !== null}>
              Dismiss
            </Button>
          </div>
        ) : (
          <p role="status" className="mt-3 text-xs text-muted-foreground">
            {entry.status === "applied" ? "Applied to the report." : "Dismissed — kept for reference."}
          </p>
        )}
      </section>
    );
  }

  function CheckView({ entry, onOpenRefresh }: { entry: ReportAIActionEntry; onOpenRefresh?: () => void }) {
    const r = entry.result;
    return (
      <div className="mt-2 space-y-2">
        <ul className="space-y-1">
          {(r.checks ?? []).map((c, i) => (
            <li key={i} className="flex items-start gap-1.5 text-sm">
              {c.status === "complete" ? (
                <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden />
              ) : (
                <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden />
              )}
              <span>
                <span className="font-medium capitalize">{c.category}</span>{" "}
                <span className="text-muted-foreground">— {c.detail}</span>
              </span>
            </li>
          ))}
        </ul>
        {r.stale ? (
          <div className="rounded-lg bg-amber-500/10 p-2 text-xs text-amber-700 dark:text-amber-400">
            <p>{r.stale.message}</p>
            <p className="mt-0.5">AI will not describe stale analyses as current.</p>
            {onOpenRefresh ? (
              <Button size="sm" variant="outline" className="mt-1.5" onClick={onOpenRefresh}>
                Refresh Report
              </Button>
            ) : null}
          </div>
        ) : null}
        {(r.issues ?? []).length > 0 ? (
          <p className="text-xs text-muted-foreground">
            {r.issues!.length} suggestion{r.issues!.length === 1 ? "" : "s"} listed above need review.
          </p>
        ) : null}
        {(r.ai_observations ?? []).length > 0 ? (
          <ul className="space-y-1" aria-label="AI observations">
            {r.ai_observations!.map((o, i) => (
              <li key={i} className="text-xs text-muted-foreground">
                • <span className="font-medium text-foreground">{o.title}</span> — {o.reason}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    );
  }

  function RestructureView({ entry }: { entry: ReportAIActionEntry }) {
    const preview = entry.result.preview ?? [];
    return (
      <ol className="mt-2 space-y-1" aria-label="Proposed structure">
        {preview.map((p) => (
          <li key={p.section_id} className="flex items-center gap-2 rounded-lg border border-border bg-surface px-2.5 py-1.5 text-sm">
            <ListOrdered className="size-3.5 text-subtle-foreground" aria-hidden />
            <span className="text-xs text-subtle-foreground">{p.position}.</span>
            <span className="font-medium">{p.after_title}</span>
            {p.after_title !== p.before_title ? (
              <span className="text-xs text-muted-foreground">(was “{p.before_title}”)</span>
            ) : null}
          </li>
        ))}
      </ol>
    );
  }

  function RewriteView({ entry }: { entry: ReportAIActionEntry }) {
    const changes = entry.result.changes ?? [];
    return (
      <div className="mt-2 space-y-2" aria-label="Proposed rewrites">
        {changes.map((c, i) => (
          <div key={i} className="rounded-lg border border-border bg-surface p-3 text-sm">
            <p className="text-xs text-muted-foreground">Before</p>
            <p className="whitespace-pre-wrap text-muted-foreground">{c.before}</p>
            <p className="mt-2 text-xs text-muted-foreground">After</p>
            <p className="whitespace-pre-wrap">{c.after}</p>
            <p className="mt-1.5">
              <span
                className={`rounded-full px-1.5 py-0.5 text-xs font-medium ${
                  c.numbers_preserved
                    ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
                    : "bg-destructive/10 text-destructive"
                }`}
              >
                {c.numbers_preserved ? "Numbers unchanged" : "Numbers changed — review required"}
              </span>
            </p>
            <ClaimBadges claims={c.claims ?? []} />
          </div>
        ))}
      </div>
    );
  }

  function SuggestionsView({ entry }: { entry: ReportAIActionEntry }) {
    const suggestions = entry.result.suggestions ?? [];
    return (
      <ul className="mt-2 space-y-2" aria-label="AI suggestions">
        {suggestions.map((s, i) => (
          <li key={i} className="rounded-lg border border-border bg-surface p-3 text-sm">
            <p className="font-medium">{s.title}</p>
            {s.reason ? <p className="mt-0.5 text-xs text-muted-foreground">{s.reason}</p> : null}
            {s.type === "missing_analysis" ? (
              <p className="mt-1.5 text-xs text-muted-foreground">
                Souly can suggest analyses, but no result exists yet.{" "}
                {report.dataset_id ? (
                  <a className="underline underline-offset-2" href={`/datasets/${report.dataset_id}`}>
                    Open the dataset to run this analysis
                  </a>
                ) : (
                  "Open the model workspace to run this analysis."
                )}
              </p>
            ) : null}
          </li>
        ))}
      </ul>
    );
  }
}

const LABELS: Record<string, string> = {
  executive_summary: "Executive summary",
  conclusion: "Conclusion",
  rewrite: "Rewrite",
  restructure: "Structure suggestion",
  missing_analysis: "Missing analysis",
  check: "Report check",
  assistant: "Assistant",
};
