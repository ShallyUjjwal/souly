"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, Loader2, Pencil, Sparkles } from "lucide-react";
import { SuggestedQuestions } from "@/components/analyst/suggested-questions";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import type {
  AnalysisBrief,
  ConversationResponse,
  MessageResponse,
} from "@/lib/types";
import { formatRelativeDate } from "@/lib/format";
import { QuestionInput } from "@/components/analyst/question-input";
import { VisualizationRenderer, derivedVisualizationType } from "@/components/charts/renderer";
import { ChartContainer } from "@/components/charts/chart-container";
import { InsightList, flattenInsights } from "@/components/insights/insight-components";
import { EvidencePanel } from "@/components/evidence/evidence-panel";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

/** Assistant block: the verified analysis attached to a conversational turn. */
function AssistantAnalysisBlock({
  analysis,
  onAsk,
}: {
  analysis: AnalysisBrief;
  onAsk?: (question: string) => void;
}) {
  const insights = flattenInsights(analysis.insights);
  const suggested = analysis.insights?.suggested_analyses ?? [];
  const result = analysis.result;
  if (!result) return null;

  return (
    <div className="mt-4 space-y-4">
      <ChartContainer
        title={analysis.visualization?.primary.title ?? "Result"}
        description={
          analysis.visualization?.primary.description ??
          `Answer to “${analysis.question}”`
        }
        source={analysis.visualization?.primary.reason ?? undefined}
        minHeight={240}
      >
        <VisualizationRenderer
          type={analysis.visualization?.primary.type ?? derivedVisualizationType(result)}
          result={result}
        />
      </ChartContainer>
      {insights.length > 0 ? <InsightList insights={insights.slice(0, 3)} /> : null}
      <div className="grid gap-4 lg:grid-cols-2">
        <EvidencePanel
          analysis={analysis}
          datasetName={analysis.dataset_name ?? undefined}
        />
        {suggested.length > 0 ? (
          <div>
            <h3 className="text-sm font-semibold tracking-tight">Continue exploring</h3>
            <p className="mt-1 text-xs text-subtle-foreground">
              Suggestions re-run as fresh analyses against the same dataset.
            </p>
            <SuggestedQuestions
              className="mt-3"
              questions={suggested.map((s) => s.question)}
              onSelect={onAsk}
            />
          </div>
        ) : null}
      </div>
    </div>
  );
}

function MessageView({
  message,
  analysis,
  onAsk,
}: {
  message: MessageResponse;
  analysis: AnalysisBrief | null;
  onAsk?: (question: string) => void;
}) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-panel rounded-br-sm bg-accent px-4 py-2.5 text-sm leading-6 text-accent-foreground">
          {message.content}
        </div>
      </div>
    );
  }
  return (
    <div className="flex justify-start">
      <div className="w-full max-w-2xl">
        <div className="flex items-center gap-2">
          <span className="flex size-6 items-center justify-center rounded-md bg-accent text-[11px] font-bold text-accent-foreground">
            S
          </span>
          <span className="text-xs font-medium text-muted-foreground">Souly</span>
        </div>
        <p className="mt-2 text-sm leading-6">{message.content}</p>
        {analysis && message.analysis_id === analysis.analysis_id ? (
          <AssistantAnalysisBlock analysis={analysis} onAsk={onAsk} />
        ) : message.analysis_id ? (
          // Earlier turns (and every turn after a reload) link to their
          // persisted, already-verified analysis instead of re-running it.
          <Link
            href={`/analysis/${message.analysis_id}`}
            className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
          >
            View verified analysis
            <ArrowRight className="size-3.5" aria-hidden />
          </Link>
        ) : null}
      </div>
    </div>
  );
}

function ConversationTitle({
  id,
  title,
  onRenamed,
}: {
  id: string;
  title: string | null;
  onRenamed: (title: string) => void;
}) {
  const [editing, setEditing] = React.useState(false);
  const [draft, setDraft] = React.useState(title ?? "");
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  function start() {
    setDraft(title ?? "");
    setError(null);
    setEditing(true);
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    const next = draft.trim();
    if (!next) {
      setError("Enter a title.");
      return;
    }
    if (next === title) {
      setEditing(false);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const updated = await api.renameConversation(id, next);
      onRenamed(updated.title ?? next);
      setEditing(false);
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The conversation couldn't be renamed.");
    } finally {
      setSaving(false);
    }
  }

  if (!editing) {
    return (
      <div className="flex items-start gap-2">
        <h1 className="text-page font-semibold tracking-[-0.035em]">{title ?? "Untitled conversation"}</h1>
        <Button variant="ghost" size="icon" aria-label="Rename conversation" onClick={start} className="mt-1 shrink-0">
          <Pencil className="size-4" aria-hidden />
        </Button>
      </div>
    );
  }

  return (
    <form onSubmit={save} className="flex flex-wrap items-center gap-2" aria-label="Rename conversation">
      <label htmlFor="conversation-title" className="sr-only">
        Conversation title
      </label>
      <Input
        id="conversation-title"
        value={draft}
        maxLength={255}
        autoFocus
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") setEditing(false);
        }}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? "conversation-title-error" : undefined}
        className="min-w-0 flex-1 sm:max-w-md"
      />
      <Button type="submit" size="sm" loading={saving}>
        Save
      </Button>
      <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(false)} disabled={saving}>
        Cancel
      </Button>
      {error ? (
        <p id="conversation-title-error" role="alert" className="w-full text-xs text-destructive">
          {error}
        </p>
      ) : null}
    </form>
  );
}

export default function ConversationPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [conversation, setConversation] = React.useState<ConversationResponse | null>(null);
  const [notFound, setNotFound] = React.useState(false);
  const [draft, setDraft] = React.useState("");
  const [sending, setSending] = React.useState(false);
  const [sendError, setSendError] = React.useState<string | null>(null);
  const [latest, setLatest] = React.useState<AnalysisBrief | null>(null);
  const [investigating, setInvestigating] = React.useState(false);
  const [investigation, setInvestigation] = React.useState<{
    question: string;
    answer: string | null;
    key_findings: { fact: string; analysis_id: string }[];
    limitations: string[];
    suggested_next_questions: string[];
    status: string;
  } | null>(null);

  React.useEffect(() => {
    let alive = true;
    setConversation(null);
    setNotFound(false);
    setLatest(null);
    setInvestigation(null);
    api
      .getConversation(params.id)
      .then((c) => alive && setConversation(c))
      .catch(() => alive && setNotFound(true));
    return () => {
      alive = false;
    };
  }, [params.id]);

  async function handleSend(q: string) {
    if (!conversation || sending) return;
    setSending(true);
    setSendError(null);
    const optimistic: MessageResponse = {
      id: `pending-${Date.now()}`,
      role: "user",
      content: q,
      analysis_id: null,
      created_at: new Date().toISOString(),
    };
    setConversation((prev) =>
      prev ? { ...prev, messages: [...prev.messages, optimistic] } : prev,
    );
    try {
      const turn = await api.postConversationMessage(
        conversation.id,
        q,
        conversation.dataset_id,
      );
      // Refresh the full history so the optimistic bubble is replaced by the
      // server's own records.
      const refreshed = await api.getConversation(conversation.id);
      setConversation(refreshed);
      setLatest(turn.analysis);
      setInvestigation(null);
    } catch (e) {
      setConversation((prev) =>
        prev
          ? { ...prev, messages: prev.messages.filter((m) => m.id !== optimistic.id) }
          : prev,
      );
      setSendError(
        e instanceof ApiError ? e.friendlyMessage : "The message couldn't be sent.",
      );
    } finally {
      setSending(false);
    }
  }

  async function handleInvestigate(q: string) {
    if (!conversation || investigating) return;
    setInvestigating(true);
    setSendError(null);
    try {
      const agent = await api.startInvestigation(conversation.id, q);
      setInvestigation({
        question: agent.question,
        answer: agent.answer,
        key_findings: agent.key_findings,
        limitations: agent.limitations,
        suggested_next_questions: agent.suggested_next_questions,
        status: agent.status,
      });
      const refreshed = await api.getConversation(conversation.id);
      setConversation(refreshed);
    } catch (e) {
      setSendError(
        e instanceof ApiError ? e.friendlyMessage : "The investigation couldn't be started.",
      );
    } finally {
      setInvestigating(false);
    }
  }

  if (notFound) {
    return (
      <div className="mx-auto w-full max-w-3xl px-5 py-16 sm:px-6 lg:px-10">
        <div className="rounded-panel border border-border bg-surface p-8 text-center shadow-panel">
          <h1 className="text-section font-semibold">Conversation not found</h1>
          <p className="mt-1 text-xs text-muted-foreground">
            It may have been deleted, or you may no longer have access to it.
          </p>
          <Button className="mt-4" onClick={() => router.push("/conversations")}>
            Back to conversations
          </Button>
        </div>
      </div>
    );
  }

  if (!conversation) {
    return (
      <div className="mx-auto w-full max-w-4xl space-y-6 px-5 py-10 sm:px-6 lg:px-10" aria-busy="true">
        <Skeleton className="h-3 w-24" />
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-16 w-3/4" />
        <Skeleton className="h-48 w-full" />
      </div>
    );
  }

  return (
    <div className="mx-auto w-full max-w-4xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <Link
        href="/conversations"
        className="inline-flex items-center gap-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft className="size-3.5" aria-hidden />
        Conversations
      </Link>

      <header className="mt-4 border-b border-border pb-6">
        <p className="mb-2 text-[11px] font-medium uppercase tracking-[0.12em] text-subtle-foreground">
          Conversation
        </p>
        <ConversationTitle
          id={conversation.id}
          title={conversation.title}
          onRenamed={(title) => setConversation((prev) => (prev ? { ...prev, title } : prev))}
        />
        <p className="mt-2 text-xs text-muted-foreground">
          Started {formatRelativeDate(conversation.created_at).toLowerCase()} · every answer
          is produced by a verified query.
        </p>
      </header>

      <div className="mt-8 space-y-8">
        {conversation.messages.map((m) => (
          <MessageView
            key={m.id}
            message={m}
            analysis={latest}
            onAsk={sending ? undefined : (q) => void handleSend(q)}
          />
        ))}
      </div>

      {investigation ? (
        <section className="mt-8 rounded-panel border border-border bg-surface p-5 shadow-panel" aria-label="Investigation result">
          <div className="flex items-center gap-2">
            <Sparkles className="size-4 text-accent" aria-hidden />
            <h2 className="text-sm font-semibold tracking-tight">Investigation</h2>
          </div>
          <p className="mt-2 text-sm font-medium">“{investigation.question}”</p>
          {investigation.answer ? (
            <p className="mt-2 text-sm leading-relaxed">{investigation.answer}</p>
          ) : null}
          {investigation.key_findings.length > 0 ? (
            <ul className="mt-3 space-y-1.5">
              {investigation.key_findings.map((f, i) => (
                <li key={i} className="flex items-start gap-2 text-sm text-muted-foreground">
                  <span className="mt-1.5 size-1 shrink-0 rounded-full bg-subtle-foreground" aria-hidden />
                  <span>
                    {f.fact}{" "}
                    <Link
                      href={`/analysis/${f.analysis_id}`}
                      className="underline decoration-subtle-foreground underline-offset-2 hover:text-foreground"
                    >
                      (evidence)
                    </Link>
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
          {investigation.limitations.length > 0 ? (
            <ul className="mt-3 space-y-1 border-t border-border pt-3">
              {investigation.limitations.map((l, i) => (
                <li key={i} className="text-xs text-warning">
                  {l}
                </li>
              ))}
            </ul>
          ) : null}
          {investigation.suggested_next_questions.length > 0 ? (
            <div className="mt-3 flex flex-wrap gap-2">
              {investigation.suggested_next_questions.slice(0, 4).map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => void handleSend(q)}
                  className="rounded-full border border-border bg-surface px-3.5 py-1.5 text-sm text-muted-foreground transition-colors hover:border-border-strong hover:text-foreground"
                >
                  {q}
                </button>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}

      {sendError ? (
        <p role="alert" className="mt-4 text-sm text-destructive">
          {sendError}
        </p>
      ) : null}

      <div className="sticky bottom-0 mt-10 bg-gradient-to-t from-background via-background to-transparent pb-4 pt-6">
        {sending || investigating ? (
          <p className="mb-2 flex items-center gap-2 text-xs text-subtle-foreground" role="status">
            <Loader2 className="size-3.5 animate-spin" aria-hidden />
            {investigating ? "Investigating (multi-step analysis)…" : "Analyzing…"}
          </p>
        ) : null}
        <QuestionInput
          id="conversation-follow-up"
          value={draft}
          onValueChange={setDraft}
          placeholder="Ask a follow-up..."
          hint={false}
          onSubmit={handleSend}
          loading={sending}
        />
        <div className="mt-2 flex justify-end">
          <Button
            variant="outline"
            size="sm"
            disabled={investigating || sending || draft.trim().length === 0}
            onClick={() => {
              const q = draft.trim();
              setDraft("");
              void handleInvestigate(q);
            }}
          >
            <Sparkles aria-hidden />
            Deep investigation
          </Button>
        </div>
      </div>
    </div>
  );
}
