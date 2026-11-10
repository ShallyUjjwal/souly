"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Loader2, MessageSquareText, Plus, Trash2 } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { ConversationSummaryResponse, Dataset } from "@/lib/types";
import { formatRelativeDate } from "@/lib/format";
import { PageHeader } from "@/components/ui/page-header";
import { SearchInput } from "@/components/ui/search-input";
import { Select } from "@/components/ui/select";
import { Modal } from "@/components/ui/overlays";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";

export default function ConversationsPage() {
  const router = useRouter();
  const [conversations, setConversations] = React.useState<
    ConversationSummaryResponse[] | null
  >(null);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadToken, setReloadToken] = React.useState(0);
  const [query, setQuery] = React.useState("");

  const [createOpen, setCreateOpen] = React.useState(false);
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [selectedDataset, setSelectedDataset] = React.useState("");
  const [creating, setCreating] = React.useState(false);
  const [createError, setCreateError] = React.useState<string | null>(null);
  const [deletingId, setDeletingId] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    setConversations(null);
    api
      .listConversations()
      .then((c) => alive && setConversations(c))
      .catch(
        () =>
          alive && setError("We couldn't load your conversations. Please try again."),
      );
    return () => {
      alive = false;
    };
  }, [reloadToken]);

  const visible = React.useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return conversations ?? [];
    return (conversations ?? []).filter((conversation) =>
      (conversation.title ?? "untitled conversation").toLowerCase().includes(needle),
    );
  }, [conversations, query]);

  async function openCreate() {
    setCreateOpen(true);
    setCreateError(null);
    if (datasets === null) {
      try {
        const all = await api.listDatasets();
        const ready = all.filter((d) => d.status === "ready");
        setDatasets(ready);
        setSelectedDataset(ready[0]?.id ?? "");
      } catch {
        setDatasets([]);
      }
    }
  }

  async function handleCreate() {
    if (!selectedDataset || creating) return;
    setCreating(true);
    setCreateError(null);
    try {
      const conversation = await api.createConversation(selectedDataset);
      router.push(`/conversations/${conversation.id}`);
    } catch (e) {
      setCreateError(
        e instanceof ApiError ? e.friendlyMessage : "The conversation couldn't be created.",
      );
      setCreating(false);
    }
  }

  async function handleDelete(conversation: ConversationSummaryResponse) {
    if (deletingId) return;
    if (!window.confirm("Delete this conversation? Linked analyses are kept.")) return;
    setDeletingId(conversation.id);
    try {
      await api.deleteConversation(conversation.id);
      setConversations((prev) => prev?.filter((c) => c.id !== conversation.id) ?? null);
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The conversation couldn't be deleted.");
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="mx-auto w-full max-w-4xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Analysis"
        title="Conversations"
        description="Ongoing investigations across multiple questions. Each answer still runs through the verified pipeline."
        actions={
          <Button onClick={() => void openCreate()}>
            <Plus aria-hidden />
            New conversation
          </Button>
        }
      />

      {error ? (
        <ErrorState
          className="mt-8"
          title="Conversations couldn't be loaded"
          description={error}
          onRetry={() => setReloadToken((token) => token + 1)}
        />
      ) : conversations === null ? (
        <LoadingState className="mt-8" label="Loading conversations" rows={4} />
      ) : conversations.length === 0 ? (
        <EmptyState
          className="mt-8"
          icon={<MessageSquareText aria-hidden />}
          title="No conversations yet"
          description="Start a conversation on a dataset to investigate it across multiple questions, keeping context between answers."
          action={
            <Button variant="outline" onClick={() => void openCreate()}>
              <Plus aria-hidden />
              Start a conversation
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
              placeholder="Search conversations…"
              aria-label="Search conversations"
            />
            <p className="text-xs text-subtle-foreground sm:ml-auto" aria-live="polite">
              {visible.length} of {conversations.length}
            </p>
          </div>

          {visible.length === 0 ? (
            <EmptyState
              className="mt-8"
              icon={<MessageSquareText aria-hidden />}
              title="No conversations match that search"
              description="Try a different title, or clear the search to see everything."
              action={
                <Button variant="outline" size="sm" onClick={() => setQuery("")}>
                  Clear search
                </Button>
              }
            />
          ) : (
            <ul className="mt-6 divide-y divide-border/70 overflow-hidden rounded-panel border border-border bg-surface shadow-panel">
              {visible.map((conversation) => (
                <li
                  key={conversation.id}
                  className="group flex items-center gap-2 px-4 transition-colors hover:bg-surface-muted/40 sm:px-5"
                >
                  <Link
                    href={`/conversations/${conversation.id}`}
                    className="flex min-w-0 flex-1 items-center gap-3 py-3.5"
                  >
                    <span className="hidden size-8 shrink-0 items-center justify-center rounded-lg border border-border bg-surface-raised text-subtle-foreground sm:flex">
                      <MessageSquareText className="size-3.5" aria-hidden />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[13px] font-medium group-hover:text-accent">
                        {conversation.title ?? "Untitled conversation"}
                      </span>
                      <span className="mt-0.5 block text-[11px] text-subtle-foreground">
                        {conversation.message_count} message
                        {conversation.message_count === 1 ? "" : "s"} ·{" "}
                        {formatRelativeDate(conversation.updated_at)}
                      </span>
                    </span>
                  </Link>
                  <button
                    type="button"
                    aria-label={`Delete ${conversation.title ?? "conversation"}`}
                    disabled={deletingId === conversation.id}
                    onClick={() => void handleDelete(conversation)}
                    className="rounded p-1.5 text-subtle-foreground opacity-0 transition-opacity hover:bg-surface-muted hover:text-destructive focus-visible:opacity-100 disabled:opacity-50 group-hover:opacity-100"
                  >
                    {deletingId === conversation.id ? (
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

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New conversation"
        description="Choose the dataset you want to keep asking about."
        footer={
          <>
            <Button variant="ghost" size="sm" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              onClick={() => void handleCreate()}
              disabled={!selectedDataset || creating}
            >
              {creating ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
              Start conversation
            </Button>
          </>
        }
      >
        <div className="space-y-1.5">
          <label
            htmlFor="conversation-dataset"
            className="text-xs font-medium text-foreground"
          >
            Dataset
          </label>
          {datasets === null ? (
            <p className="text-xs text-muted-foreground">Loading datasets…</p>
          ) : datasets.length === 0 ? (
            <p className="text-xs leading-5 text-muted-foreground">
              No ready datasets. Upload one on the{" "}
              <Link href="/datasets" className="underline">
                datasets page
              </Link>{" "}
              first.
            </p>
          ) : (
            <Select
              id="conversation-dataset"
              value={selectedDataset}
              onChange={(event) => setSelectedDataset(event.target.value)}
            >
              {datasets.map((dataset) => (
                <option key={dataset.id} value={dataset.id}>
                  {dataset.name}
                </option>
              ))}
            </Select>
          )}
          {createError ? (
            <p role="alert" className="pt-2 text-xs text-destructive">
              {createError}
            </p>
          ) : null}
        </div>
      </Modal>
    </div>
  );
}
