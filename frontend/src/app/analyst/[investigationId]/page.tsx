"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type {
  AnalystFinding,
  AnalystInvestigationDetail,
  AnalystStepDetail,
} from "@/lib/types";
import type { AnalysisResultData, VisualizationType } from "@/lib/types";
import { VisualizationRenderer, derivedVisualizationType } from "@/components/charts/renderer";
import { ChartContainer } from "@/components/charts/chart-container";
import { statusBadgeVariant } from "@/components/analyst/investigation-status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronRight,
  CircleDot,
  CircleX,
  Clock,
  FileText,
  LayoutGrid,
  Loader2,
  Pause,
  Play,
  SearchCheck,
  SkipForward,
  Sparkles,
} from "lucide-react";

/** Visualization dict shape (mirrors the backend's visualization recommendation). */
interface StepVisualization {
  primary?: { title?: string; description?: string; reason?: string; type?: VisualizationType };
}

const STEP_STATUS_ICON: Record<AnalystStepDetail["status"], React.ReactNode> = {
  completed: <Check className="size-4 text-success" aria-hidden />,
  running: <Loader2 className="size-4 animate-spin text-accent" aria-hidden />,
  pending: <CircleDot className="size-4 text-subtle-foreground" aria-hidden />,
  failed: <CircleX className="size-4 text-destructive" aria-hidden />,
  skipped: <SkipForward className="size-4 text-subtle-foreground" aria-hidden />,
  cancelled: <CircleX className="size-4 text-subtle-foreground" aria-hidden />,
};

const FINDING_BADGE: Record<AnalystFinding["status"], { label: string; variant: "success" | "accent" | "warning" }> = {
  verified: { label: "Verified", variant: "success" },
  supported: { label: "Supported", variant: "accent" },
  inconclusive: { label: "Inconclusive", variant: "warning" },
};

/** Step chart: the verified analysis's recommended visualization, never a new render path. */
function StepChart({ step }: { step: AnalystStepDetail }) {
  const analysis = step.analysis;
  const result = analysis?.result as AnalysisResultData | null | undefined;
  if (!analysis || !result) return null;
  const visualization = (analysis.visualization ?? null) as StepVisualization | null;
  return (
    <div className="mt-3">
      <ChartContainer
        title={visualization?.primary?.title ?? step.title}
        description={visualization?.primary?.description ?? step.question}
        source={visualization?.primary?.reason ?? undefined}
        minHeight={220}
      >
        <VisualizationRenderer
          type={visualization?.primary?.type ?? derivedVisualizationType(result)}
          result={result}
        />
      </ChartContainer>
    </div>
  );
}

function StepRow({ step }: { step: AnalystStepDetail }) {
  const [open, setOpen] = React.useState(false);
  const expandable = Boolean(step.analysis?.result) || Boolean(step.error);
  return (
    <li className="border-b border-border last:border-b-0">
      <div className="flex items-start gap-3 px-4 py-3">
        <span className="mt-0.5 shrink-0">{STEP_STATUS_ICON[step.status]}</span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">{step.title}</span>
            <Badge variant="outline">{step.step_type.replaceAll("_", " ")}</Badge>
            {step.origin !== "plan" ? (
              <Badge variant="default">{step.origin}</Badge>
            ) : null}
          </div>
          <p className="mt-0.5 truncate text-xs text-subtle-foreground">{step.question}</p>
          {step.result_summary ? (
            <p className="mt-1 text-sm text-muted-foreground">{step.result_summary}</p>
          ) : null}
          {step.error ? (
            <p role="alert" className="mt-1 text-sm text-destructive">
              {step.error}
            </p>
          ) : null}
          {expandable ? (
            <>
              <Button
                size="sm"
                variant="ghost"
                className="mt-1 px-2"
                aria-expanded={open}
                onClick={() => setOpen((v) => !v)}
              >
                {open ? <ChevronDown aria-hidden /> : <ChevronRight aria-hidden />}
                {step.analysis ? "View analysis" : "Details"}
              </Button>
              {open ? (
                <div className="pb-3">
                  <StepChart step={step} />
                  {step.analysis_id ? (
                    <Link
                      href={`/analysis/${step.analysis_id}`}
                      className="mt-2 inline-block text-xs text-accent underline-offset-4 hover:underline"
                    >
                      Open full analysis
                    </Link>
                  ) : null}
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      </div>
    </li>
  );
}

function FindingCard({ finding }: { finding: AnalystFinding }) {
  const badge = FINDING_BADGE[finding.status];
  return (
    <Card>
      <CardContent className="space-y-2 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={badge.variant}>{badge.label}</Badge>
          <span className="text-sm font-semibold">{finding.title}</span>
        </div>
        <p className="text-sm text-muted-foreground">{finding.statement}</p>
        {finding.evidence.length > 0 ? (
          <div className="flex flex-wrap gap-1.5">
            {finding.evidence.map((e, i) => (
              <Badge key={i} variant="outline">
                {e.metric}: {e.value}
              </Badge>
            ))}
          </div>
        ) : null}
        {finding.source_analysis_ids.length > 0 ? (
          <Link
            href={`/analysis/${finding.source_analysis_ids[0]}`}
            className="inline-block text-xs text-accent underline-offset-4 hover:underline"
          >
            View analysis
          </Link>
        ) : null}
      </CardContent>
    </Card>
  );
}

export default function InvestigationWorkspacePage() {
  const params = useParams<{ investigationId: string }>();
  const investigationId = params.investigationId;
  const router = useRouter();

  const [detail, setDetail] = React.useState<AnalystInvestigationDetail | null>(null);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [actionError, setActionError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState<string | null>(null);
  const [followUp, setFollowUp] = React.useState("");
  const [planPreview, setPlanPreview] = React.useState<{
    steps: AnalystStepDetail[];
    estimated_analyses: number;
  } | null>(null);

  const load = React.useCallback(async () => {
    try {
      const d = await api.getInvestigation(investigationId);
      setDetail(d);
      setLoadError(null);
      if (d.status === "awaiting_approval" && d.steps.length > 0) {
        setPlanPreview({
          steps: d.steps,
          estimated_analyses: d.steps.filter((s) => s.step_type !== "synthesis").length,
        });
      }
    } catch (err) {
      setLoadError(
        err instanceof ApiError
          ? err.friendlyMessage
          : "We couldn't load this investigation. Please try again.",
      );
    }
  }, [investigationId]);

  React.useEffect(() => {
    void load();
  }, [load]);

  async function runAction(name: string, fn: () => Promise<unknown>) {
    setBusy(name);
    setActionError(null);
    try {
      await fn();
      await load();
    } catch (err) {
      setActionError(
        err instanceof ApiError
          ? err.friendlyMessage
          : "That action failed. Please try again.",
      );
    } finally {
      setBusy(null);
    }
  }

  const plan = () =>
    runAction("plan", async () => {
      const preview = await api.generateInvestigationPlan(investigationId);
      setPlanPreview({ steps: preview.steps as AnalystStepDetail[], estimated_analyses: preview.estimated_analyses });
    });

  const run = () =>
    runAction("run", async () => {
      await api.approveInvestigation(investigationId);
      const d = await api.runInvestigation(investigationId);
      setDetail(d);
    });

  if (loadError) {
    return (
      <div className="mx-auto w-full max-w-5xl px-5 py-8 sm:px-6 lg:px-10">
        <div role="alert" className="rounded-panel border border-destructive/25 bg-destructive-muted/40 p-6">
          <h1 className="text-section font-semibold">This investigation couldn&apos;t be loaded</h1>
          <p className="mt-1 text-sm text-muted-foreground">{loadError}</p>
          <Button variant="outline" size="sm" className="mt-4" onClick={() => router.push("/analyst")}>
            Back to AI Analyst
          </Button>
        </div>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="mx-auto w-full max-w-5xl space-y-4 px-5 py-8 sm:px-6 lg:px-10" aria-busy="true">
        <Skeleton className="h-3 w-24" />
        <Skeleton className="h-9 w-2/3" />
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  const status = detail.status;
  const isDraft = status === "draft";
  const awaitingApproval = status === "awaiting_approval";
  const isRunning = status === "running" || status === "planning";
  const isFinished = status === "completed" || status === "failed";
  const terminal = status === "completed" || status === "failed" || status === "cancelled";
  const canPause = status === "running" || status === "planning";

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6 px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="mb-2 text-[11px] font-medium uppercase tracking-[0.12em] text-subtle-foreground">
            AI Analyst investigation
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-page font-semibold tracking-[-0.035em]">
              {detail.title || "Investigation"}
            </h1>
            <Badge variant={statusBadgeVariant(status)}>
              {isRunning ? "Investigating" : status.replaceAll("_", " ")}
            </Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">{detail.goal}</p>
          <p className="mt-1 text-xs text-subtle-foreground">
            {detail.source_label} · budget {detail.steps.length}/{detail.max_steps} steps ·{" "}
            {detail.adaptive_steps_used} adaptive follow-ups
            {detail.runtime_seconds != null ? ` · ${Math.round(detail.runtime_seconds)}s` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {canPause ? (
            <Button
              variant="outline"
              disabled={busy !== null}
              onClick={() => runAction("pause", () => api.pauseInvestigation(investigationId))}
            >
              <Pause aria-hidden />
              Pause
            </Button>
          ) : null}
          {status === "paused" ? (
            <Button
              disabled={busy !== null}
              onClick={() => runAction("resume", () => api.resumeInvestigation(investigationId))}
            >
              <Play aria-hidden />
              Resume
            </Button>
          ) : null}
          {!terminal ? (
            <Button
              variant="outline"
              disabled={busy !== null}
              onClick={() => runAction("cancel", () => api.cancelInvestigation(investigationId))}
            >
              Cancel
            </Button>
          ) : null}
        </div>
      </div>

      {actionError ? (
        <Card>
          <CardContent className="flex items-start gap-2 p-4">
            <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
            <p role="alert" className="text-sm text-muted-foreground">{actionError}</p>
          </CardContent>
        </Card>
      ) : null}

      {detail.budget_exhausted && detail.stop_reason ? (
        <Card>
          <CardContent className="flex items-start gap-2 p-4">
            <Clock className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
            <p className="text-sm text-muted-foreground">
              The investigation stopped early: {detail.stop_reason}. Completed findings are kept.
            </p>
          </CardContent>
        </Card>
      ) : null}

      {/* Plan approval gate (§9) */}
      {isDraft ? (
        <Card>
          <CardContent className="space-y-3 p-6 text-center">
            <SearchCheck className="mx-auto size-8 text-subtle-foreground" aria-hidden />
            <h2 className="text-sm font-semibold">Ready to plan this investigation</h2>
            <p className="mx-auto max-w-md text-sm text-muted-foreground">
              Souly&apos;s AI will propose a bounded plan of analyses. You review and approve
              it before anything runs.
            </p>
            <Button onClick={plan} disabled={busy !== null}>
              {busy === "plan" ? <Loader2 className="animate-spin" aria-hidden /> : <Sparkles aria-hidden />}
              Create plan
            </Button>
          </CardContent>
        </Card>
      ) : null}

      {awaitingApproval && planPreview ? (
        <Card>
          <CardContent className="space-y-3 p-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold">Souly wants to investigate</h2>
              <Badge variant="accent">
                Estimated analyses: {planPreview.estimated_analyses}
              </Badge>
            </div>
            <ol className="list-inside list-decimal space-y-1 text-sm text-muted-foreground">
              {planPreview.steps.map((s) => (
                <li key={s.id}>
                  <span className="font-medium text-foreground">{s.title}</span>
                  {" — "}
                  {s.question}
                </li>
              ))}
            </ol>
            <div className="flex flex-wrap justify-end gap-2">
              <Button variant="ghost" onClick={plan} disabled={busy !== null}>
                Re-plan
              </Button>
              <Button variant="outline" onClick={() => runAction("cancel", () => api.cancelInvestigation(investigationId))} disabled={busy !== null}>
                Cancel
              </Button>
              <Button onClick={run} disabled={busy !== null}>
                {busy === "run" ? <Loader2 className="animate-spin" aria-hidden /> : <Play aria-hidden />}
                Run investigation
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* Plan / step timeline */}
      {detail.steps.length > 0 ? (
        <Card>
          <CardContent className="p-0">
            <h2 className="border-b border-border px-4 py-3 text-sm font-semibold">Plan</h2>
            <ul>
              {detail.steps.map((s) => (
                <StepRow key={s.id} step={s} />
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}

      {/* Findings + summary */}
      {detail.summary ? (
        <Card>
          <CardContent className="space-y-2 p-4">
            <h2 className="text-sm font-semibold">Summary</h2>
            <p className="text-sm text-muted-foreground">{detail.summary}</p>
          </CardContent>
        </Card>
      ) : null}

      {detail.findings.length > 0 ? (
        <div className="space-y-3">
          <h2 className="text-sm font-semibold">
            Findings{" "}
            <span className="text-subtle-foreground">({detail.findings.length})</span>
          </h2>
          {detail.findings.map((f) => (
            <FindingCard key={f.id} finding={f} />
          ))}
        </div>
      ) : null}

      {detail.limitations.length > 0 && isFinished ? (
        <ul className="space-y-1">
          {detail.limitations.map((l, i) => (
            <li key={i} className="text-xs text-subtle-foreground">
              Note: {l}
            </li>
          ))}
        </ul>
      ) : null}

      {/* Follow-up + artifacts */}
      {isFinished ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardContent className="space-y-2 p-4">
              <h2 className="text-sm font-semibold">Ask a follow-up</h2>
              <p className="text-xs text-subtle-foreground">
                One more bounded analysis, keeping the investigation&apos;s context.
              </p>
              <div className="flex gap-2">
                <Input
                  value={followUp}
                  onChange={(e) => setFollowUp(e.target.value)}
                  placeholder="What about by product category?"
                  aria-label="Follow-up question"
                />
                <Button
                  disabled={busy !== null || !followUp.trim()}
                  onClick={() =>
                    runAction("follow-up", async () => {
                      await api.followUpInvestigation(investigationId, followUp.trim());
                      setFollowUp("");
                    })
                  }
                >
                  {busy === "follow-up" ? (
                    <Loader2 className="animate-spin" aria-hidden />
                  ) : null}
                  Ask
                </Button>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="space-y-2 p-4">
              <h2 className="text-sm font-semibold">Create artifacts</h2>
              <p className="text-xs text-subtle-foreground">
                Turn the completed steps into a report or a dashboard.
              </p>
              <div className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  disabled={busy !== null}
                  onClick={() =>
                    runAction("report", async () => {
                      const r = await api.createReportFromInvestigation(investigationId);
                      router.push(`/reports/${r.report_id}`);
                    })
                  }
                >
                  <FileText aria-hidden />
                  Create report
                </Button>
                <Button
                  variant="outline"
                  disabled={busy !== null}
                  onClick={() =>
                    runAction("dashboard", async () => {
                      const d = await api.createDashboardFromInvestigation(investigationId);
                      router.push(`/dashboard/${d.dashboard_id}`);
                    })
                  }
                >
                  <LayoutGrid aria-hidden />
                  Create dashboard
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
