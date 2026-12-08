"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Check,
  Copy,
  Loader2,
  MoreHorizontal,
  Pencil,
  Plus,
  Share2,
  Sparkles,
  Trash2,
  CalendarClock,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useAutosave } from "@/lib/use-autosave";
import type {
  AvailableAnalysis,
  ReportBlockRendered,
  ReportBlockType,
  ReportDetail,
  ReportSectionEntry,
  ReportUpdateInput,
} from "@/lib/types";
import {
  ANALYSIS_BACKED,
  AnalysisPickerDialog,
  BlockPalette,
  ConfirmDialog,
  ReportBlockView,
  ReportEmptyState,
  type SaveBlockContent,
} from "@/components/reports/report-components";
import {
  DropdownMenu,
  ExportMenu,
  RefreshDialog,
  ScheduleDialog,
  ShareDialog,
} from "@/components/reports/report-distribution";
import { Button } from "@/components/ui/button";
import { AIReportAssistant } from "@/components/reports/ai-assistant";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const AUTOSAVE_MS = 700;

type ReportMeta = { name: string; description: string };

function errorText(e: unknown, fallback: string): string {
  return e instanceof ApiError ? e.friendlyMessage : fallback;
}

function isConflict(e: unknown): boolean {
  return e instanceof ApiError && e.status === 409;
}

/** Blocks that need a verified analysis; picking them opens the picker. */
const ANALYSIS_BLOCK_TYPES: readonly ReportBlockType[] = ANALYSIS_BACKED;

export default function ReportBuilderPage() {
  const params = useParams<{ reportId: string }>();
  const [report, setReport] = React.useState<ReportDetail | null>(null);
  const [notFound, setNotFound] = React.useState(false);
  const [loadError, setLoadError] = React.useState<string | null>(null);

  const [editMode, setEditMode] = React.useState(false);
  const [busy, setBusy] = React.useState<string | null>(null);
  const [editError, setEditError] = React.useState<string | null>(null);

  // Autosaved metadata (700ms debounce; server value wins on load). The
  // report's updated_at travels with each save so a change made in another
  // tab is reported as a conflict instead of being overwritten.
  const [nameValue, setNameValue] = React.useState("");
  const [descriptionValue, setDescriptionValue] = React.useState("");
  const [nameError, setNameError] = React.useState<string | null>(null);
  const metaExpected = React.useRef<string | null>(null);
  const meta = useAutosave<ReportMeta>(
    async (value) => {
      const input: ReportUpdateInput = {
        description: value.description.trim() ? value.description : null,
        expected_updated_at: metaExpected.current,
      };
      if (value.name.trim()) input.name = value.name.trim();
      const updated = await api.updateReport(params.reportId, input);
      metaExpected.current = updated.updated_at;
      setReport((prev) =>
        prev
          ? { ...prev, name: updated.name, description: updated.description, updated_at: updated.updated_at }
          : prev,
      );
    },
    { delay: AUTOSAVE_MS },
  );

  // Inline section rename and guarded deletes.
  const [renaming, setRenaming] = React.useState<{ id: string; value: string; error: string | null } | null>(
    null,
  );
  const [confirmSection, setConfirmSection] = React.useState<ReportSectionEntry | null>(null);
  const [confirmBlock, setConfirmBlock] = React.useState<ReportBlockRendered | null>(null);

  // Section selected in the sidebar (where new blocks land).
  const [activeSectionId, setActiveSectionId] = React.useState<string | null>(null);

  // Dialogs.
  const [pickerState, setPickerState] = React.useState<{
    blockType: ReportBlockType;
    sectionId: string | null;
  } | null>(null);
  const [textDialog, setTextDialog] = React.useState<{
    blockType: "title" | "text";
    sectionId: string | null;
  } | null>(null);
  const [proposal, setProposal] = React.useState<{
    name: string;
    sections: { title: string; description: string | null; analysis_ids: string[] }[];
  } | null>(null);

  // Phase 22 distribution dialogs + toast.
  const [shareOpen, setShareOpen] = React.useState(false);
  const [scheduleOpen, setScheduleOpen] = React.useState(false);
  const [refreshOpen, setRefreshOpen] = React.useState(false);
  // Phase 24: AI Report Assistant side panel.
  const [aiOpen, setAiOpen] = React.useState(false);
  const [toast, setToast] = React.useState<string | null>(null);
  const showToast = React.useCallback((message: string) => {
    setToast(message);
    setTimeout(() => setToast(null), 6000);
  }, []);

  React.useEffect(() => {
    let alive = true;
    setReport(null);
    setNotFound(false);
    setLoadError(null);
    api
      .getReport(params.reportId)
      .then((r) => {
        if (!alive) return;
        setReport(r);
        setNameValue(r.name);
        setDescriptionValue(r.description ?? "");
        metaExpected.current = r.updated_at;
        setActiveSectionId(r.sections[0]?.id ?? null);
      })
      .catch((e) => {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 404) setNotFound(true);
        else
          setLoadError(
            e instanceof ApiError ? e.friendlyMessage : "Something went wrong loading this report.",
          );
      });
    return () => {
      alive = false;
    };
  }, [params.reportId]);

  // Any report the server returns (status change, AI apply) is the newest
  // version this page has seen: later metadata saves are checked against it.
  React.useEffect(() => {
    if (report?.updated_at) metaExpected.current = report.updated_at;
  }, [report?.updated_at]);

  function changeName(value: string) {
    setNameValue(value);
    if (!value.trim()) {
      // Never silently fall back to the old name: say why nothing is saved.
      setNameError("A report name is required. The last saved name is kept until you enter one.");
      meta.cancel();
      return;
    }
    setNameError(null);
    meta.schedule({ name: value, description: descriptionValue });
  }

  function changeDescription(value: string) {
    setDescriptionValue(value);
    meta.schedule({ name: nameValue, description: value });
  }

  async function reloadLatest() {
    try {
      const fresh = await api.getReport(params.reportId);
      meta.cancel();
      metaExpected.current = fresh.updated_at;
      setReport(fresh);
      setNameValue(fresh.name);
      setDescriptionValue(fresh.description ?? "");
      setNameError(null);
    } catch (e) {
      setEditError(errorText(e, "The report couldn't be reloaded."));
    }
  }

  async function saveMetaAnyway() {
    try {
      // Explicit choice: overwrite the other change with this page's text.
      const fresh = await api.getReport(params.reportId);
      metaExpected.current = fresh.updated_at;
      await meta.retry();
    } catch {
      // The hook reports the failure.
    }
  }

  async function run(label: string, action: () => Promise<ReportDetail | void>) {
    setBusy(label);
    setEditError(null);
    try {
      const updated = await action();
      if (updated) setReport(updated);
    } catch (e) {
      setEditError(e instanceof ApiError ? e.friendlyMessage : "The change couldn't be saved.");
    } finally {
      setBusy(null);
    }
  }

  // ------------------------------------------------------------- mutations

  const addSection = (title: string) =>
    run("section", async () => {
      const section = await api.addSection(params.reportId, { title });
      setActiveSectionId(section.id);
      setReport((prev) =>
        prev
          ? {
              ...prev,
              sections: [...prev.sections, section].sort(
                (a, b) => a.position - b.position,
              ),
            }
          : prev,
      );
    });

  async function submitRename(section: ReportSectionEntry) {
    if (!renaming || renaming.id !== section.id) return;
    const title = renaming.value.trim();
    if (!title) {
      setRenaming({ ...renaming, error: "A section title is required." });
      return;
    }
    if (title === section.title) {
      setRenaming(null);
      return;
    }
    setBusy("section");
    try {
      const updated = await api.updateSection(params.reportId, section.id, {
        title,
        expected_updated_at: section.updated_at || null,
      });
      setReport((prev) =>
        prev
          ? { ...prev, sections: prev.sections.map((entry) => (entry.id === updated.id ? updated : entry)) }
          : prev,
      );
      setRenaming(null);
    } catch (e) {
      // Keep the editor open with the typed title so nothing is lost.
      setRenaming((prev) =>
        prev && prev.id === section.id
          ? { ...prev, error: errorText(e, "The section couldn't be renamed.") }
          : prev,
      );
    } finally {
      setBusy(null);
    }
  }

  const deleteSection = (sectionId: string) => {
    setConfirmSection(null);
    return run("section", async () => {
      await api.deleteSection(params.reportId, sectionId);
      // A deleted section must not stay the target for new blocks or the AI
      // summary: the next request would 404 with REPORT_SECTION_NOT_FOUND.
      setActiveSectionId((current) => (current === sectionId ? null : current));
      return api.getReport(params.reportId);
    });
  };

  const moveSection = (section: ReportSectionEntry, dir: -1 | 1) => {
    if (!report) return;
    const ids = report.sections.map((s) => s.id);
    const i = ids.indexOf(section.id);
    const j = i + dir;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    return run("section", async () => {
      const sections = await api.reorderSections(params.reportId, ids);
      setReport((prev) =>
        prev
          ? {
              ...prev,
              sections: [...sections].sort((a, b) => a.position - b.position),
            }
          : prev,
      );
    });
  };

  const addBlock = (blockType: ReportBlockType, sectionId: string | null) => {
    if (ANALYSIS_BLOCK_TYPES.includes(blockType)) {
      setPickerState({ blockType, sectionId });
      return;
    }
    if (blockType === "title" || blockType === "text") {
      setTextDialog({ blockType, sectionId });
      return;
    }
    // divider
    void run("block", () => api.addBlock(params.reportId, { block_type: blockType, section_id: sectionId }));
  };

  const removeBlock = (block: ReportBlockRendered) => {
    setConfirmBlock(null);
    return run("block", async () => {
      await api.deleteBlock(params.reportId, block.id);
      return api.getReport(params.reportId);
    });
  };

  // Narrative text is the user's own writing: confirm before removing it.
  // Analysis-backed blocks can be added back from the picker at any time.
  const requestRemoveBlock = (block: ReportBlockRendered) => {
    if (block.block_type === "text") setConfirmBlock(block);
    else void removeBlock(block);
  };

  const saveBlockContent: SaveBlockContent = async (block, content, expectedUpdatedAt) => {
    const updated = await api.updateBlock(params.reportId, block.id, {
      content,
      expected_updated_at: expectedUpdatedAt,
    });
    const saved = updated.blocks.find((entry) => entry.id === block.id);
    if (!saved) throw new Error("This block no longer exists.");
    // Merge only this block: other blocks may have unsaved local edits.
    setReport((prev) =>
      prev ? { ...prev, blocks: prev.blocks.map((entry) => (entry.id === saved.id ? saved : entry)) } : prev,
    );
    return saved;
  };

  const configureBlock = (block: ReportBlockRendered, configuration: Record<string, unknown>) =>
    run("block", () => api.updateBlock(params.reportId, block.id, { configuration }));

  const toggleWidth = (block: ReportBlockRendered) =>
    run("block", () =>
      api.updateBlock(params.reportId, block.id, { width: block.width === 2 ? 1 : 2 }),
    );

  // Blocks move within their own section (or the report start); the server
  // needs the full block list, so only this group's order changes in it.
  const moveBlock = (block: ReportBlockRendered, dir: -1 | 1) => {
    if (!report) return;
    const group = report.blocks.filter((b) => b.section_id === block.section_id).map((b) => b.id);
    const i = group.indexOf(block.id);
    const j = i + dir;
    if (i < 0 || j < 0 || j >= group.length) return;
    [group[i], group[j]] = [group[j], group[i]];
    let k = 0;
    const ids = report.blocks.map((b) => (b.section_id === block.section_id ? group[k++] : b.id));
    return run("block", () => api.reorderBlocks(params.reportId, ids));
  };

  const pickAnalysis = (analysis: AvailableAnalysis) => {
    if (!pickerState) return;
    const { blockType, sectionId } = pickerState;
    setPickerState(null);
    void run("block", async () => {
      const added = await api.addAnalysisToReport(params.reportId, {
        analysis_id: analysis.analysis_id,
        block_type: blockType,
        section_id: sectionId,
      });
      if (added.already_present) {
        showToast(`That analysis is already in this report as a ${blockType.replace("_", " ")} block. Nothing was added.`);
        return;
      }
      return api.getReport(params.reportId);
    });
  };

  const createTextBlock = (blockType: "title" | "text", sectionId: string | null, value: string) => {
    setTextDialog(null);
    void run("block", () =>
      api.addBlock(params.reportId, {
        block_type: blockType,
        section_id: sectionId,
        content: blockType === "title" ? { text: value } : { body: value },
      }),
    );
  };

  const toggleStatus = () => {
    if (!report) return;
    const next = report.status === "final" ? "draft" : "final";
    return run("status", async () => {
      // Save a pending title edit first so the two never cross.
      await meta.flush().catch(() => undefined);
      return api.updateReport(params.reportId, { status: next });
    });
  };

  const suggestStructure = async () => {
    if (!report) return;
    setBusy("structure");
    setEditError(null);
    try {
      const res = await api.proposeReportStructure(params.reportId, report.name);
      setProposal({
        name: res.proposal.name,
        sections: res.proposal.sections.map((s) => ({
          title: s.title,
          description: s.description ?? null,
          analysis_ids: s.analysis_ids,
        })),
      });
    } catch (e) {
      setEditError(e instanceof ApiError ? e.friendlyMessage : "The AI assistant is unavailable.");
    } finally {
      setBusy(null);
    }
  };

  const applyProposal = async () => {
    if (!proposal) return;
    setBusy("structure");
    setEditError(null);
    try {
      // One request, one transaction: every section and block is created, or
      // nothing is (no half-applied structure after a failure).
      const res = await api.applyReportStructure(params.reportId, {
        sections: proposal.sections.map((section) => ({
          title: section.title,
          description: section.description,
          analysis_ids: section.analysis_ids,
        })),
        block_type: "analysis",
      });
      setProposal(null);
      setReport(res.report);
      const skipped = res.skipped_analysis_ids.length;
      showToast(
        skipped > 0
          ? `Structure applied. ${skipped} ${skipped === 1 ? "analysis was" : "analyses were"} already in the report and ${skipped === 1 ? "was" : "were"} not added again.`
          : `Structure applied: ${res.created_sections} sections, ${res.added_analyses} analyses.`,
      );
    } catch (e) {
      setEditError(e instanceof ApiError ? e.friendlyMessage : "The structure couldn't be applied.");
    } finally {
      setBusy(null);
    }
  };

  const generateSummary = () =>
    run("summary", async () => {
      await api.generateReportSummary(params.reportId, activeSectionId);
      return api.getReport(params.reportId);
    });

  // ------------------------------------------------------------- rendering

  if (notFound) {
    return (
      <div className="mx-auto w-full max-w-3xl px-6 py-16 text-center lg:px-10">
        <h1 className="text-lg font-semibold">Report not found</h1>
        <p className="mt-1 text-sm text-muted-foreground">It may have been deleted.</p>
        <Link href="/reports" className="mt-4 inline-block">
          <Button>Back to reports</Button>
        </Link>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="mx-auto w-full max-w-3xl px-6 py-16 text-center lg:px-10">
        <h1 className="text-lg font-semibold">Something went wrong</h1>
        <p className="mt-1 text-sm text-muted-foreground">{loadError}</p>
        <Link href="/reports" className="mt-4 inline-block">
          <Button variant="outline">Back to reports</Button>
        </Link>
      </div>
    );
  }

  if (!report) {
    return (
      <div className="mx-auto w-full max-w-6xl space-y-6 px-5 py-10 sm:px-6 lg:px-10" aria-busy="true">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-4 w-96" />
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Skeleton className="h-52 rounded-xl" />
          <Skeleton className="h-52 rounded-xl" />
        </div>
      </div>
    );
  }

  // Group blocks: uncategorized first, then each section in order.
  const groups: { section: ReportSectionEntry | null; blocks: ReportBlockRendered[] }[] = [
    { section: null, blocks: report.blocks.filter((b) => b.section_id === null) },
    ...report.sections.map((s) => ({
      section: s,
      blocks: report.blocks.filter((b) => b.section_id === s.id),
    })),
  ];
  const hasAnyBlock = report.blocks.length > 0;

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <Link
        href="/reports"
        className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft className="size-3.5" aria-hidden />
        Reports
      </Link>

      <header className="mt-4 flex flex-col gap-3">
        <h1 className="sr-only">{report.name || "Untitled report"}</h1>
        <div className="min-w-0">
          <input
            value={nameValue}
            onChange={(e) => changeName(e.target.value)}
            onBlur={() => void meta.flush().catch(() => undefined)}
            aria-label="Report name"
            aria-invalid={nameError ? true : undefined}
            className="w-full max-w-xl rounded-control border border-transparent bg-transparent px-1.5 py-1 text-page font-semibold tracking-[-0.035em] outline-none transition-colors hover:border-border focus:border-border-strong focus:bg-surface"
          />
          <textarea
            value={descriptionValue}
            onChange={(e) => changeDescription(e.target.value)}
            onBlur={() => void meta.flush().catch(() => undefined)}
            aria-label="Report description"
            rows={2}
            placeholder={editMode ? "Add a description…" : ""}
            className="mt-1 w-full max-w-xl resize-none rounded-lg border border-transparent bg-transparent px-1 py-0.5 text-sm text-muted-foreground outline-none transition-colors placeholder:text-subtle-foreground hover:border-border focus:border-border-strong focus:bg-surface"
          />
          <p className="mt-1 px-1 text-xs text-subtle-foreground" aria-live="polite">
            {report.source_label} · {report.status}
            {meta.status === "pending" || meta.status === "saving"
              ? " · Saving…"
              : meta.status === "saved"
                ? " · Saved"
                : ""}
          </p>
          {nameError ? (
            <p role="alert" className="mt-1 px-1 text-xs text-destructive">
              {nameError}
            </p>
          ) : null}
          {meta.status === "error" ? (
            <div role="alert" className="mt-1 flex flex-wrap items-center gap-2 px-1 text-xs text-destructive">
              <span>{errorText(meta.error, "The change couldn't be saved.")}</span>
              {isConflict(meta.error) ? (
                <>
                  <button
                    type="button"
                    className="font-medium underline underline-offset-2"
                    onClick={() => void reloadLatest()}
                  >
                    Reload latest
                  </button>
                  <button
                    type="button"
                    className="font-medium underline underline-offset-2"
                    onClick={() => void saveMetaAnyway()}
                  >
                    Save mine anyway
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  className="font-medium underline underline-offset-2"
                  onClick={() => void meta.retry().catch(() => undefined)}
                >
                  Retry save
                </button>
              )}
            </div>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {busy ? (
            <span className="flex items-center gap-1.5 text-xs text-subtle-foreground" role="status">
              <Loader2 className="size-3.5 animate-spin" aria-hidden /> Working…
            </span>
          ) : null}
          <ExportMenu report={report} onDone={showToast} />
          <Button variant="outline" size="sm" onClick={() => setAiOpen((v) => !v)} aria-expanded={aiOpen}>
            <Sparkles aria-hidden />
            AI Assist
          </Button>
          <Button variant="outline" size="sm" onClick={() => setShareOpen(true)}>
            <Share2 aria-hidden />
            Share
          </Button>
          <DropdownMenu
            label="More"
            icon={<MoreHorizontal aria-hidden />}
            items={[
              {
                label: "Refresh data",
                onSelect: () => setRefreshOpen(true),
              },
              {
                label: "Schedule delivery",
                icon: <CalendarClock className="size-3.5" aria-hidden />,
                onSelect: () => setScheduleOpen(true),
              },
              {
                label: "Copy share link",
                icon: <Copy className="size-3.5" aria-hidden />,
                onSelect: () => setShareOpen(true),
              },
            ]}
          />
          <Button variant="outline" size="sm" onClick={() => void generateSummary()} disabled={busy !== null}>
            <Sparkles aria-hidden />
            Executive summary
          </Button>
          <Button variant="outline" size="sm" onClick={() => void suggestStructure()} disabled={busy !== null}>
            Suggest structure
          </Button>
          <Button variant="outline" size="sm" onClick={() => void toggleStatus()} disabled={busy !== null}>
            {report.status === "final" ? <Pencil aria-hidden /> : <Check aria-hidden />}
            {report.status === "final" ? "Reopen as draft" : "Mark final"}
          </Button>
          {editMode ? (
            <Button variant="outline" size="sm" onClick={() => setEditMode(false)}>
              <Check aria-hidden />
              Done
            </Button>
          ) : (
            <Button variant="outline" size="sm" onClick={() => setEditMode(true)}>
              <Pencil aria-hidden />
              Edit report
            </Button>
          )}
        </div>
      </header>

      {editError ? (
        <p role="alert" className="mt-3 text-sm text-destructive">
          {editError}
        </p>
      ) : null}

      {proposal ? (
        <div className="mt-4 rounded-xl border border-border bg-surface p-4">
          <h2 className="text-sm font-semibold">Suggested structure</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            {proposal.name} — {proposal.sections.length} sections over the report&apos;s verified
            analyses. Applying creates the sections and embeds each analysis.
          </p>
          <ul className="mt-2 space-y-1">
            {proposal.sections.map((s, i) => (
              <li key={i} className="text-sm">
                <span className="font-medium">{s.title}</span>
                <span className="ml-2 text-xs text-subtle-foreground">
                  {s.analysis_ids.length} analysis{s.analysis_ids.length === 1 ? "" : "es"}
                </span>
              </li>
            ))}
          </ul>
          <div className="mt-3 flex gap-2">
            <Button size="sm" onClick={() => void applyProposal()} disabled={busy !== null}>
              {busy === "structure" ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden />
              ) : null}
              Apply structure
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setProposal(null)}>
              Discard
            </Button>
          </div>
        </div>
      ) : null}

      <div className="mt-6 grid gap-6 lg:grid-cols-[16rem_1fr]">
        {/* Sections sidebar */}
        <aside aria-label="Report sections">
          <div className="rounded-xl border border-border bg-surface p-3">
            <h3 className="px-1 pb-2 text-xs font-medium uppercase tracking-wider text-subtle-foreground">
              Sections
            </h3>
            <ul className="space-y-0.5">
              <li>
                <button
                  type="button"
                  onClick={() => setActiveSectionId(null)}
                  className={cn(
                    "w-full rounded-lg px-2 py-1.5 text-left text-sm transition-colors hover:bg-surface-muted",
                    activeSectionId === null && "bg-surface-muted font-medium",
                  )}
                >
                  Report start
                </button>
              </li>
              {report.sections.map((s) =>
                renaming?.id === s.id ? (
                  <li key={s.id} className="space-y-1 px-1 py-1">
                    <input
                      autoFocus
                      aria-label="Section title"
                      value={renaming.value}
                      maxLength={255}
                      onChange={(e) => setRenaming({ ...renaming, value: e.target.value, error: null })}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void submitRename(s);
                        if (e.key === "Escape") setRenaming(null);
                      }}
                      className="w-full rounded-lg border border-border bg-surface px-2 py-1 text-sm outline-none focus:border-border-strong"
                    />
                    {renaming.error ? (
                      <p role="alert" className="text-[11px] text-destructive">
                        {renaming.error}
                      </p>
                    ) : null}
                    <div className="flex gap-1">
                      <Button size="sm" variant="outline" onClick={() => void submitRename(s)} disabled={busy !== null}>
                        Save
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setRenaming(null)}>
                        Cancel
                      </Button>
                    </div>
                  </li>
                ) : (
                <li key={s.id} className="group/section flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setActiveSectionId(s.id)}
                    className={cn(
                      "min-w-0 flex-1 truncate rounded-lg px-2 py-1.5 text-left text-sm transition-colors hover:bg-surface-muted",
                      activeSectionId === s.id && "bg-surface-muted font-medium",
                    )}
                  >
                    {s.title}
                  </button>
                  {editMode ? (
                    <span className="flex shrink-0">
                      <button
                        type="button"
                        aria-label={`Rename section ${s.title}`}
                        onClick={() => setRenaming({ id: s.id, value: s.title, error: null })}
                        className="rounded p-1 text-subtle-foreground hover:text-foreground"
                      >
                        <Pencil className="size-3" aria-hidden />
                      </button>
                      <button
                        type="button"
                        aria-label={`Move section ${s.title} up`}
                        disabled={s.position === 0}
                        onClick={() => void moveSection(s, -1)}
                        className="rounded p-1 text-subtle-foreground hover:text-foreground disabled:opacity-40"
                      >
                        <ArrowUp className="size-3" aria-hidden />
                      </button>
                      <button
                        type="button"
                        aria-label={`Move section ${s.title} down`}
                        disabled={s.position === report.sections.length - 1}
                        onClick={() => void moveSection(s, 1)}
                        className="rounded p-1 text-subtle-foreground hover:text-foreground disabled:opacity-40"
                      >
                        <ArrowDown className="size-3" aria-hidden />
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete section ${s.title}`}
                        onClick={() => setConfirmSection(s)}
                        className="rounded p-1 text-subtle-foreground hover:text-destructive"
                      >
                        <Trash2 className="size-3" aria-hidden />
                      </button>
                    </span>
                  ) : null}
                </li>
                ),
              )}
            </ul>
            {editMode ? (
              <div className="mt-2">
                <SectionCreator onCreate={(title) => void addSection(title)} disabled={busy !== null} />
              </div>
            ) : null}
          </div>

          {editMode ? (
            <div className="mt-4">
              <BlockPalette onPick={(type) => addBlock(type, activeSectionId)} />
            </div>
          ) : null}
        </aside>

        {/* Document canvas */}
        <div>
          {!hasAnyBlock ? (
            <ReportEmptyState />
          ) : (
            <div className="space-y-8">
              {groups
                .filter((g) => g.blocks.length > 0 || g.section !== null)
                .map((g, gi) => (
                  <section key={g.section?.id ?? `top-${gi}`} aria-label={g.section?.title ?? "Report start"}>
                    {g.section ? (
                      <h2 className="mb-3 border-b border-border pb-2 text-base font-semibold tracking-tight">
                        {g.section.title}
                      </h2>
                    ) : null}
                    {g.blocks.length === 0 ? (
                      <p className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-xs text-subtle-foreground">
                        Empty section — add blocks from the palette.
                      </p>
                    ) : (
                      <div className="grid grid-cols-1 items-start gap-4 md:grid-cols-2">
                        {g.blocks.map((b, bi) => (
                          <div key={b.id} className={cn("relative", editMode && "pt-3")}>
                            {editMode ? (
                              <div className="absolute -top-2 right-2 z-10 flex gap-0.5 rounded-lg border border-border bg-surface p-0.5 shadow-sm">
                                <button
                                  type="button"
                                  aria-label="Move block up"
                                  disabled={bi === 0 || busy !== null}
                                  onClick={() => void moveBlock(b, -1)}
                                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground disabled:opacity-40"
                                >
                                  <ArrowUp className="size-3" aria-hidden />
                                </button>
                                <button
                                  type="button"
                                  aria-label="Move block down"
                                  disabled={bi === g.blocks.length - 1 || busy !== null}
                                  onClick={() => void moveBlock(b, 1)}
                                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-foreground disabled:opacity-40"
                                >
                                  <ArrowDown className="size-3" aria-hidden />
                                </button>
                                {ANALYSIS_BLOCK_TYPES.includes(b.block_type) ? (
                                  <button
                                    type="button"
                                    aria-label={b.width === 2 ? "Shrink block" : "Widen block"}
                                    onClick={() => void toggleWidth(b)}
                                    className="rounded p-1 text-[10px] font-semibold text-subtle-foreground hover:bg-surface-muted hover:text-foreground"
                                  >
                                    {b.width === 2 ? "1×" : "2×"}
                                  </button>
                                ) : null}
                                <button
                                  type="button"
                                  aria-label="Remove block"
                                  disabled={busy !== null}
                                  onClick={() => requestRemoveBlock(b)}
                                  className="rounded p-1 text-subtle-foreground hover:bg-surface-muted hover:text-destructive disabled:opacity-40"
                                >
                                  <Trash2 className="size-3" aria-hidden />
                                </button>
                              </div>
                            ) : null}
                            <ReportBlockView
                              block={b}
                              editMode={editMode}
                              onSaveContent={saveBlockContent}
                              onConfigure={(blk, configuration) => void configureBlock(blk, configuration)}
                            />
                            {b.analysis_id && b.analysis_available ? (
                              <Link
                                href={`/analysis/${b.analysis_id}`}
                                className="mt-1 inline-block px-1 text-xs text-muted-foreground underline-offset-2 hover:text-foreground hover:underline"
                              >
                                Open analysis
                              </Link>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    )}
                  </section>
                ))}
            </div>
          )}

          {editMode && !hasAnyBlock ? (
            <p className="mt-4 text-center text-xs text-subtle-foreground">
              Switch to edit mode and use the palette on the left to add blocks.
            </p>
          ) : null}
        </div>
      </div>

      {pickerState ? (
        <AnalysisPickerDialog
          reportId={report.id}
          onAdd={pickAnalysis}
          onClose={() => setPickerState(null)}
        />
      ) : null}

      {textDialog ? (
        <TextBlockDialog
          blockType={textDialog.blockType}
          onCreate={(value) => createTextBlock(textDialog.blockType, textDialog.sectionId, value)}
          onClose={() => setTextDialog(null)}
        />
      ) : null}

      <ConfirmDialog
        open={confirmSection !== null}
        title="Delete section?"
        message={(() => {
          const count = confirmSection
            ? report.blocks.filter((b) => b.section_id === confirmSection.id).length
            : 0;
          return (
            <>
              &ldquo;{confirmSection?.title}&rdquo; and its {count} {count === 1 ? "block" : "blocks"} will be
              permanently removed from this report. Analyses and datasets are not deleted.
            </>
          );
        })()}
        confirmLabel="Delete section"
        busy={busy !== null}
        onConfirm={() => confirmSection && void deleteSection(confirmSection.id)}
        onCancel={() => setConfirmSection(null)}
      />
      <ConfirmDialog
        open={confirmBlock !== null}
        title="Remove text block?"
        message="This text will be permanently removed from the report."
        confirmLabel="Remove text"
        busy={busy !== null}
        onConfirm={() => confirmBlock && void removeBlock(confirmBlock)}
        onCancel={() => setConfirmBlock(null)}
      />

      {shareOpen ? <ShareDialog report={report} onClose={() => setShareOpen(false)} /> : null}
      <AIReportAssistant
        report={report}
        open={aiOpen}
        onClose={() => setAiOpen(false)}
        onReportUpdated={(updated) => setReport(updated)}
        onNotify={showToast}
        onOpenRefresh={() => setRefreshOpen(true)}
      />
      {scheduleOpen ? <ScheduleDialog report={report} onClose={() => setScheduleOpen(false)} /> : null}
      {refreshOpen ? (
        <RefreshDialog
          reportId={report.id}
          onClose={() => {
            setRefreshOpen(false);
            api.getReport(params.reportId).then((r) => setReport(r)).catch(() => undefined);
          }}
          onDone={showToast}
        />
      ) : null}

      {toast ? (
        <div
          role="status"
          className="fixed bottom-6 left-1/2 z-50 -translate-x-1/2 rounded-full border border-border bg-surface px-4 py-2 text-sm shadow-lg"
        >
          {toast}
        </div>
      ) : null}
    </div>
  );
}


function SectionCreator({
  onCreate,
  disabled,
}: {
  onCreate: (title: string) => void;
  disabled: boolean;
}) {
  const [title, setTitle] = React.useState("");
  return (
    <div className="flex gap-1.5">
      <input
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && title.trim()) {
            onCreate(title.trim());
            setTitle("");
          }
        }}
        placeholder="New section…"
        aria-label="New section title"
        className="min-w-0 flex-1 rounded-lg border border-border bg-surface px-2 py-1.5 text-sm outline-none focus:border-border-strong"
      />
      <Button
        variant="outline"
        size="sm"
        onClick={() => {
          if (title.trim()) {
            onCreate(title.trim());
            setTitle("");
          }
        }}
        disabled={disabled || !title.trim()}
      >
        <Plus className="size-3.5" aria-hidden />
        Add
      </Button>
    </div>
  );
}

function TextBlockDialog({
  blockType,
  onCreate,
  onClose,
}: {
  blockType: "title" | "text";
  onCreate: (value: string) => void;
  onClose: () => void;
}) {
  const [value, setValue] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const max = blockType === "title" ? 500 : 20000;

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label={`Add ${blockType} block`}>
      <div className="absolute inset-0 bg-foreground/20" onClick={onClose} />
      <div className="absolute left-1/2 top-1/2 w-full max-w-lg -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-surface p-5 shadow-xl">
        <h2 className="text-sm font-semibold tracking-tight">
          {blockType === "title" ? "Add title" : "Add text"}
        </h2>
        {blockType === "title" ? (
          <input
            autoFocus
            value={value}
            maxLength={max}
            onChange={(e) => setValue(e.target.value)}
            placeholder="e.g. Revenue Performance"
            className="mt-3 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm outline-none focus:border-border-strong"
          />
        ) : (
          <textarea
            autoFocus
            value={value}
            maxLength={max}
            onChange={(e) => setValue(e.target.value)}
            rows={6}
            placeholder="Write narrative text for the report…"
            className="mt-3 w-full resize-none rounded-lg border border-border bg-surface px-3 py-2 text-sm outline-none focus:border-border-strong"
          />
        )}
        {error ? (
          <p role="alert" className="mt-2 text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            size="sm"
            onClick={() => {
              if (!value.trim()) {
                setError(blockType === "title" ? "A title is required." : "The text can't be empty.");
                return;
              }
              onCreate(value.trim());
            }}
            disabled={!value.trim()}
          >
            Add {blockType} block
          </Button>
        </div>
      </div>
    </div>
  );
}
