"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ChevronDown,
  Download,
  FileText,
  LayoutGrid,
  RotateCcw,
  ShieldCheck,
} from "lucide-react";

import { AddToBoardDialog } from "@/components/dashboards/dashboard-components";
import { AddToReportDialog } from "@/components/reports/report-components";
import { Button as UIButton } from "@/components/ui/button";
import { Button } from "@/components/ui/button";
import { api, ApiError, getCachedAnalysis } from "@/lib/api";
import { executedSql, type CachedAnalysis, type VisualizationType } from "@/lib/types";
import { formatInteger } from "@/lib/format";
import { AnalysisStatusBadge } from "@/components/analyst/analysis-status";
import { FRIENDLY_ANALYSIS_ERRORS } from "@/lib/api";
import { SuggestedQuestions } from "@/components/analyst/suggested-questions";
import { VisualizationRenderer, derivedVisualizationType } from "@/components/charts/renderer";
import { ChartContainer } from "@/components/charts/chart-container";
import {
  InsightList,
  LimitationCard,
  flattenInsights,
} from "@/components/insights/insight-components";
import { EvidencePanel } from "@/components/evidence/evidence-panel";
import { ReviewPanel } from "@/components/reviews/review-panel";
import { DataTable } from "@/components/ui/data-table";
import { MetricCard } from "@/components/ui/metric-card";
import { SQLPanel } from "@/components/ui/sql-panel";
import { StatusBadge } from "@/components/ui/status-badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Breadcrumb } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/feedback";

function humanize(column: string): string {
  const spaced = column.replaceAll("_", " ").trim();
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export default function AnalysisPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  // Always start null so the server-rendered skeleton and the first client
  // render agree; the session cache is applied inside the effect below.
  const [analysis, setAnalysis] = React.useState<CachedAnalysis | null>(null);
  const [notFound, setNotFound] = React.useState(false);
  const [loadError, setLoadError] = React.useState<string | null>(null);
  const [reloadToken, setReloadToken] = React.useState(0);
  const [submittedFollowUp, setSubmittedFollowUp] = React.useState<string | null>(null);
  const [clarifyDraft, setClarifyDraft] = React.useState("");
  const [clarifying, setClarifying] = React.useState(false);
  const [clarifyError, setClarifyError] = React.useState<string | null>(null);
  const [boardDialogOpen, setBoardDialogOpen] = React.useState(false);
  const [reportDialogOpen, setReportDialogOpen] = React.useState(false);
  const [exporting, setExporting] = React.useState<"csv" | "xlsx" | null>(null);
  const [exportError, setExportError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    // Paint from the session cache instantly, then refresh from the backend --
    // the persisted record is the source of truth.
    setAnalysis(getCachedAnalysis(params.id) ?? null);
    setNotFound(false);
    setLoadError(null);
    api
      .getAnalysis(params.id)
      .then((a) => {
        if (!alive) return;
        setAnalysis(a);
        setLoadError(null);
      })
      .catch((e: unknown) => {
        if (!alive) return;
        const err = e as {
          status?: number;
          code?: string;
          friendlyMessage?: string;
        };
        if (err.status === 404 || err.code === "ANALYSIS_NOT_FOUND") {
          setAnalysis(null);
          setNotFound(true);
          return;
        }
        setLoadError(
          err.friendlyMessage ??
            "The analysis couldn't be loaded. Check your connection and try again.",
        );
      });
    return () => {
      alive = false;
    };
  }, [params.id, reloadToken]);

  async function handleFollowUp(q: string) {
    if (!analysis?.dataset_id) return;
    try {
      const next = await api.queryAnalysis(analysis.dataset_id, q);
      router.push(`/analysis/${next.analysis_id}`);
    } catch {
      setSubmittedFollowUp(null);
    }
  }

  async function handleExport(format: "csv" | "xlsx") {
    if (!analysis || exporting) return;
    setExporting(format);
    setExportError(null);
    try {
      const blob = await api.downloadAnalysisExport(analysis.analysis_id, format);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `souly-analysis-${analysis.analysis_id}.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      setExportError(
        error instanceof ApiError
          ? error.friendlyMessage
          : "The export couldn't be downloaded. Please try again.",
      );
    } finally {
      setExporting(null);
    }
  }

  async function handleClarifySubmit() {
    if (!analysis?.dataset_id || !clarifyDraft.trim() || clarifying) return;
    setClarifying(true);
    setClarifyError(null);
    try {
      const next = await api.queryAnalysis(
        analysis.dataset_id,
        clarifyDraft.trim(),
      );
      router.push(`/analysis/${next.analysis_id}`);
    } catch (error) {
      // Never swallow this: the user must know the answer wasn't submitted,
      // and their typed answer stays in the textarea so nothing is lost.
      setClarifying(false);
      setClarifyError(
        error instanceof ApiError
          ? error.friendlyMessage
          : "The analysis couldn't be started. Check your connection and try again.",
      );
    }
  }

  if (notFound) {
    return (
      <div className="mx-auto w-full max-w-3xl px-5 py-16 sm:px-6 lg:px-10">
        <EmptyState
          icon={<FileText aria-hidden />}
          title="Analysis not found"
          description="This analysis doesn't exist or may have been deleted."
          action={
            <Button onClick={() => router.push("/")}>
              <RotateCcw aria-hidden />
              New analysis
            </Button>
          }
        />
      </div>
    );
  }

  if (loadError && !analysis) {
    return (
      <div
        className="mx-auto w-full max-w-2xl px-5 py-16 sm:px-6 lg:px-10"
        role="alert"
      >
        <div className="rounded-panel border border-destructive/25 bg-destructive-muted/40 p-6 text-center">
          <h1 className="text-section font-semibold">Couldn&apos;t load this analysis</h1>
          <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-muted-foreground">
            {loadError}
          </p>
          <Button className="mt-4" onClick={() => setReloadToken((token) => token + 1)}>
            <RotateCcw aria-hidden />
            Retry
          </Button>
        </div>
      </div>
    );
  }

  if (!analysis) {
    return (
      <div
        className="mx-auto w-full max-w-5xl space-y-4 px-5 py-10 sm:px-6 lg:px-10"
        aria-busy="true"
      >
        <Skeleton className="h-3 w-24" />
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-4 w-1/2" />
        <div className="grid gap-3 pt-4 sm:grid-cols-3">
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
          <Skeleton className="h-20" />
        </div>
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }

  const insights = flattenInsights(analysis.insights);
  const suggested = analysis.insights?.suggested_analyses ?? [];
  const failed =
    analysis.status === "validation_failed" ||
    analysis.status === "execution_failed" ||
    analysis.status === "generation_failed";

  function friendlyAnalysisError(fallback: string): string {
    const err = analysis?.error;
    if (!err) return fallback;
    // Reuse the same friendly-message mapping the transport layer uses for API
    // errors, so an analysis returned with HTTP 201 and a 201-style error block
    // renders the same vetted text as a transport error would.
    const mapped = FRIENDLY_ANALYSIS_ERRORS[err.code];
    return mapped ?? fallback;
  }

  // ------------------------------------------------------ clarification state
  if (analysis.status === "needs_clarification" && analysis.clarification_question) {
    return (
      <div className="mx-auto w-full max-w-2xl px-5 py-16 sm:px-6 lg:px-10">
        <div className="animate-enter rounded-panel border border-warning/40 bg-warning-muted/40 p-6">
          <div className="flex items-center gap-2">
            <StatusBadge status="pending" label="One clarification needed" />
          </div>
          <h1 className="mt-3 text-section font-semibold leading-relaxed">
            {analysis.clarification_question}
          </h1>
          <div className="mt-5">
            <label
              htmlFor="clarify-answer"
              className="text-xs font-medium text-muted-foreground"
            >
              Your answer
            </label>
            <textarea
              id="clarify-answer"
              value={clarifyDraft}
              onChange={(e) => setClarifyDraft(e.target.value)}
              rows={2}
              aria-label="Your clarified question"
              placeholder="Answer in your own words — Souly will re-run the analysis…"
              className="mt-1.5 w-full resize-none rounded-control border border-border bg-surface p-3 text-sm leading-relaxed text-foreground outline-none placeholder:text-subtle-foreground focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring"
            />
            {clarifyError ? (
              <p role="alert" className="mt-2 text-sm text-destructive">
                {clarifyError}
              </p>
            ) : null}
            <div className="mt-3 flex items-center gap-2">
              <Button
                onClick={() => void handleClarifySubmit()}
                disabled={clarifying || !clarifyDraft.trim()}
                loading={clarifying}
              >
                {clarifying ? "Analyzing…" : "Run analysis"}
              </Button>
              <Button variant="ghost" size="sm" onClick={() => router.push("/")}>
                Cancel
              </Button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // --------------------------------------------------------- failed analysis
  if (failed) {
    return (
      <div className="mx-auto w-full max-w-2xl px-5 py-16 sm:px-6 lg:px-10">
        <div className="animate-enter rounded-panel border border-border bg-surface p-6 text-center shadow-panel">
          <div className="flex justify-center">
            <StatusBadge status="failed" label="Not answered" />
          </div>
          <h1 className="mt-3 text-section font-semibold">Souly could not answer this yet</h1>
          <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-muted-foreground">
            {friendlyAnalysisError(
              "This question could not be completed against this dataset. Souly only reports what it can verify from your data.",
            )}
          </p>
          <p className="mt-4 rounded-control bg-surface-muted px-4 py-2 text-sm text-muted-foreground">
            “{analysis.question}”
          </p>
          {analysis.sql && !analysis.sql.validated ? (
            <details className="mt-4 overflow-hidden rounded-panel border border-border text-left">
              <summary className="cursor-pointer px-4 py-3 text-[13px] font-medium hover:bg-surface-muted/50">
                Why it was blocked
                {analysis.sql.rejection_reasons && analysis.sql.rejection_reasons.length > 0
                  ? ` — ${analysis.sql.rejection_reasons.join(", ")}`
                  : ""}
              </summary>
              <div className="border-t border-border">
                <SQLPanel
                  sql={analysis.sql.query}
                  validated={false}
                  title="AI proposal (not run)"
                  className="rounded-none border-0 shadow-none"
                />
              </div>
            </details>
          ) : null}
          {suggested.length > 0 ? (
            <div className="mt-5 text-left">
              <SuggestedQuestions
                title="What Souly can do instead"
                questions={suggested.map((s) => s.question)}
                onSelect={(q) => {
                  setSubmittedFollowUp(q);
                  void handleFollowUp(q);
                }}
              />
            </div>
          ) : null}
          <Button variant="outline" className="mt-6" onClick={() => router.push("/")}>
            Ask a different question
          </Button>
        </div>
      </div>
    );
  }

  // ------------------------------------------------------------ main report
  const result = analysis.result;
  const vizType: VisualizationType =
    analysis.visualization?.primary.type ?? derivedVisualizationType(result!);
  const executed = analysis.evidence?.executed ?? false;

  // Only a single-row result is a verified scalar; multi-row results must not
  // be presented as headline KPIs.
  const kpis =
    result && result.row_count === 1
      ? result.columns
          .filter((column) => column.type === "numeric" || column.type === "integer")
          .slice(0, 4)
          .map((column) => ({
            column,
            value: result.rows[0]?.[column.name] ?? null,
          }))
      : [];

  return (
    <div className="mx-auto w-full max-w-6xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <Breadcrumb
        items={[
          { label: "Home", href: "/" },
          { label: "Analysis", href: "/" },
          { label: analysis.question },
        ]}
      />

      {exportError ? (
        <div
          role="alert"
          className="mt-4 rounded-control border border-destructive/30 bg-destructive-muted/40 px-4 py-2.5 text-xs text-destructive"
        >
          {exportError}
        </div>
      ) : null}

      {loadError ? (
        <div
          role="alert"
          className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-control border border-warning/40 bg-warning-muted/40 px-4 py-2.5 text-xs"
        >
          <span className="text-muted-foreground">
            Showing the last saved copy. {loadError}
          </span>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setReloadToken((token) => token + 1)}
          >
            Retry
          </Button>
        </div>
      ) : null}

      <header className="mt-5 animate-enter">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-start">
          <div className="min-w-0">
            <p className="mb-2 text-[11px] font-medium uppercase tracking-[0.12em] text-subtle-foreground">
              {analysis.analysis_type ? humanize(analysis.analysis_type) : "Analysis"}
              {analysis.dataset_id ? (
                <>
                  {" · "}
                  <Link
                    href={`/datasets/${analysis.dataset_id}`}
                    className="underline-offset-2 hover:text-foreground hover:underline"
                  >
                    Dataset
                  </Link>
                </>
              ) : null}
            </p>
            <h1 className="text-page font-semibold tracking-[-0.035em] text-foreground">
              {analysis.question}
            </h1>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <AnalysisStatusBadge status={analysis.status} />
            {analysis.status === "completed" && analysis.dataset_id ? (
              <>
                <UIButton variant="outline" size="sm" onClick={() => setBoardDialogOpen(true)}>
                  <LayoutGrid aria-hidden />
                  Add to Board
                </UIButton>
                <UIButton variant="outline" size="sm" onClick={() => setReportDialogOpen(true)}>
                  <FileText aria-hidden />
                  Add to Report
                </UIButton>
                <UIButton
                  variant="outline"
                  size="sm"
                  onClick={() => void handleExport("csv")}
                  loading={exporting === "csv"}
                  disabled={exporting !== null}
                >
                  <Download aria-hidden />
                  CSV
                </UIButton>
                <UIButton
                  variant="outline"
                  size="sm"
                  onClick={() => void handleExport("xlsx")}
                  loading={exporting === "xlsx"}
                  disabled={exporting !== null}
                >
                  <Download aria-hidden />
                  Excel
                </UIButton>
              </>
            ) : null}
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-subtle-foreground">
          {executed ? (
            <span className="inline-flex items-center gap-1 text-success">
              <ShieldCheck className="size-3" aria-hidden />
              SQL validated and executed
            </span>
          ) : null}
          {analysis.metadata ? (
            <>
              <span className="tabular-nums">
                {formatInteger(analysis.metadata.row_count)} rows returned
              </span>
              <span className="tabular-nums">
                {analysis.metadata.execution_time_ms} ms execution
              </span>
            </>
          ) : null}
          <span className="font-mono">ID {analysis.analysis_id.slice(0, 8)}</span>
        </div>

        {analysis.summary ? (
          <p className="mt-5 max-w-3xl text-[15px] leading-7 text-foreground">
            {analysis.summary}
          </p>
        ) : null}
      </header>

      <div className="mt-8 grid gap-8 lg:grid-cols-3">
        <div className="space-y-8 lg:col-span-2">
          {/* Verified scalar metrics */}
          {kpis.length > 0 ? (
            <section aria-label="Key metrics">
              <h2 className="text-section font-semibold tracking-[-0.02em]">Key metrics</h2>
              <p className="mt-1 text-xs text-muted-foreground">
                Values read directly from the executed result.
              </p>
              <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {kpis.map(({ column, value }) => (
                  <MetricCard
                    key={column.name}
                    label={humanize(column.name)}
                    value={
                      value === null || value === undefined
                        ? "—"
                        : typeof value === "number"
                          ? new Intl.NumberFormat("en-US").format(value)
                          : String(value)
                    }
                    detail={column.type === "integer" ? "Whole number" : "Numeric result"}
                  />
                ))}
              </div>
            </section>
          ) : null}

          {/* Visualization of the verified result */}
          {result ? (
            <section aria-label="Visualization">
              <ChartContainer
                title={analysis.visualization?.primary.title ?? "Result"}
                description={
                  analysis.visualization?.primary.description ??
                  `Answer to “${analysis.question}”`
                }
                source={analysis.visualization?.primary.reason ?? undefined}
              >
                <VisualizationRenderer type={vizType} result={result} />
              </ChartContainer>
            </section>
          ) : null}

          {/* Key findings — facts, observations and possible drivers */}
          {insights.length > 0 ? (
            <InsightList insights={insights} title="Key findings" />
          ) : result ? (
            <p className="text-xs text-subtle-foreground">
              No narrative findings were generated for this analysis. The query
              result below is still complete and verified.
            </p>
          ) : null}

          {/* Full result table (truth table of the executed query) */}
          {result && result.row_count > 0 ? (
            <section aria-label="Result data">
              <h2 className="text-section font-semibold tracking-[-0.02em]">Result data</h2>
              <p className="mt-1 text-xs text-muted-foreground">
                Every row returned by the executed query against this dataset.
              </p>
              <div className="mt-3">
                <DataTable
                  columns={result.columns}
                  rows={result.rows}
                  truncated={result.truncated}
                  caption={`${formatInteger(result.row_count)} rows analyzed`}
                />
              </div>
            </section>
          ) : result && result.row_count === 0 ? (
            <EmptyState
              title="No matching records"
              description="The verified query ran successfully but returned no rows. Try widening the question or checking the dataset's filters."
            />
          ) : null}

          {/* Validated SQL — collapsible, copyable */}
          {analysis.sql ? (
            <section aria-labelledby="sql-heading">
              <h2
                id="sql-heading"
                className="text-section font-semibold tracking-[-0.02em]"
              >
                Query
              </h2>
              <p className="mt-1 text-xs text-muted-foreground">
                The exact SQL the backend validated and ran. Numbers above come
                from this query — never from a language model.
              </p>
              <details className="group mt-3 overflow-hidden rounded-panel border border-border bg-surface">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-[13px] font-medium text-foreground hover:bg-surface-muted/50">
                  <span className="flex items-center gap-2">
                    <ShieldCheck
                      className={
                        analysis.sql.validated ? "size-3.5 text-success" : "size-3.5 text-warning"
                      }
                      aria-hidden
                    />
                    {analysis.sql.validated ? "Validated SQL" : "Unvalidated SQL"}
                  </span>
                  <ChevronDown
                    className="size-4 text-subtle-foreground transition-transform group-open:rotate-180"
                    aria-hidden
                  />
                </summary>
                <div className="border-t border-border">
                  <SQLPanel
                    sql={executedSql(analysis.sql) ?? analysis.sql.query}
                    validated={analysis.sql.validated}
                    title={analysis.sql.validated ? "Executed query" : "AI proposal (not run)"}
                    className="rounded-none border-0 shadow-none"
                  />
                </div>
              </details>
            </section>
          ) : null}

          {analysis.insights && analysis.insights.limitations.length > 0 ? (
            <LimitationCard message={analysis.insights.limitations.join(" ")} />
          ) : null}
          {analysis.metadata && analysis.metadata.warnings.length > 0 ? (
            <LimitationCard message={analysis.metadata.warnings.join(" ")} />
          ) : null}
          {analysis.status === "completed" ? (
            <ReviewPanel analysisId={analysis.analysis_id} analysis={analysis} />
          ) : null}
        </div>

        {/* Right rail: evidence */}
        <aside className="lg:col-span-1">
          <div className="lg:sticky lg:top-20">
            <EvidencePanel
              analysis={analysis}
              datasetName={analysis.evidence?.dataset_name ?? undefined}
            />
            {analysis.metadata ? (
              <p className="mt-3 px-1 text-[11px] leading-5 text-subtle-foreground">
                {formatInteger(analysis.metadata.row_count)} rows in the executed
                result. Numbers come from the executed query — never from a
                language model.
              </p>
            ) : null}
          </div>
        </aside>
      </div>

      {/* Suggested follow-ups */}
      {suggested.length > 0 ? (
        <section
          className="mt-12 border-t border-border pt-8"
          aria-label="Continue exploring"
        >
          <h2 className="text-section font-semibold tracking-[-0.02em]">
            Continue exploring
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Each suggestion runs as a fresh, verified analysis.
          </p>
          <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
            {suggested.map((s) => (
              <button
                key={s.question}
                type="button"
                onClick={() => {
                  setSubmittedFollowUp(s.question);
                  void handleFollowUp(s.question);
                }}
                className="rounded-panel border border-border bg-surface px-4 py-3 text-left shadow-xs transition-colors hover:border-border-strong hover:bg-surface-raised"
              >
                <span className="block text-[13px] font-medium text-foreground">
                  {s.question}
                </span>
                <span className="mt-0.5 block text-xs leading-relaxed text-muted-foreground">
                  {s.reason}
                </span>
              </button>
            ))}
          </div>
          {submittedFollowUp ? (
            <p className="mt-3 text-xs text-subtle-foreground" role="status">
              Loading “{submittedFollowUp}”…
            </p>
          ) : null}
        </section>
      ) : null}

      {boardDialogOpen && analysis.dataset_id ? (
        <AddToBoardDialog
          datasetId={analysis.dataset_id}
          analysisId={analysis.analysis_id}
          onAdded={(boardName) => {
            setBoardDialogOpen(false);
            setSubmittedFollowUp(`Added to “${boardName}”`);
          }}
          onClose={() => setBoardDialogOpen(false)}
        />
      ) : null}

      {reportDialogOpen && analysis.dataset_id ? (
        <AddToReportDialog
          datasetId={analysis.dataset_id}
          analysisId={analysis.analysis_id}
          onAdded={(reportName) => {
            setReportDialogOpen(false);
            setSubmittedFollowUp(`Added to report “${reportName}”`);
          }}
          onClose={() => setReportDialogOpen(false)}
        />
      ) : null}
    </div>
  );
}
