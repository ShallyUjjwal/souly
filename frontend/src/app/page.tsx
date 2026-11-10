"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Database,
  FileText,
  MessageSquareText,
  Rows3,
  Sparkles,
} from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type {
  CachedAnalysis,
  Dataset,
  MeResponse,
  RecentAnalysisEntry,
  ReportSummary,
} from "@/lib/types";
import { formatCompact, formatInteger, formatRelativeDate } from "@/lib/format";
import { UploadDatasetButton } from "@/components/datasets/dataset-components";
import { ActivityChart, type ActivityPoint } from "@/components/dashboard/activity-chart";
import { ActivityFeed, type ActivityEvent } from "@/components/dashboard/activity-feed";
import { AskSouly } from "@/components/dashboard/ask-souly";
import { RecentAnalyses } from "@/components/dashboard/recent-analyses";
import { RecentDatasets } from "@/components/dashboard/recent-datasets";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState, ErrorState } from "@/components/ui/feedback";
import { MetricCard } from "@/components/ui/metric-card";
import { PageHeader } from "@/components/ui/page-header";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge, type StatusTone } from "@/components/ui/status-badge";

interface DashboardData {
  datasets: Dataset[];
  reports: ReportSummary[];
  analyses: RecentAnalysisEntry[];
  analysisDetails: Record<string, CachedAnalysis>;
  me: MeResponse | null;
}

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function monthKey(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

function buildActivity(
  datasets: Dataset[],
  reports: ReportSummary[],
  analyses: RecentAnalysisEntry[],
): ActivityPoint[] {
  const months = Array.from({ length: 6 }, (_, index) => {
    const date = new Date();
    date.setDate(1);
    date.setHours(0, 0, 0, 0);
    date.setMonth(date.getMonth() - (5 - index));
    return date;
  });
  const counts = new Map(
    months.map((date) => [
      monthKey(date),
      { datasets: 0, analyses: 0, reports: 0 },
    ]),
  );

  function add(iso: string, key: "datasets" | "analyses" | "reports") {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return;
    const bucket = counts.get(monthKey(date));
    if (bucket) bucket[key] += 1;
  }

  datasets.forEach((dataset) => add(dataset.created_at, "datasets"));
  reports.forEach((report) => add(report.created_at, "reports"));
  analyses.forEach((analysis) => add(analysis.created_at, "analyses"));

  return months.map((date) => {
    const bucket = counts.get(monthKey(date)) ?? {
      datasets: 0,
      analyses: 0,
      reports: 0,
    };
    return {
      period: date.toLocaleDateString("en-US", { month: "short" }),
      dateLabel: date.toLocaleDateString("en-US", {
        month: "long",
        year: "numeric",
      }),
      ...bucket,
    };
  });
}

function buildEvents(
  datasets: Dataset[],
  reports: ReportSummary[],
  analyses: RecentAnalysisEntry[],
  analysisDetails: Record<string, CachedAnalysis>,
): ActivityEvent[] {
  const events: ActivityEvent[] = [
    ...datasets.map((dataset) => ({
      id: `dataset-${dataset.id}`,
      type: "dataset" as const,
      title: dataset.name,
      meta: `Dataset uploaded · ${formatCompact(dataset.row_count)} rows`,
      date: dataset.created_at,
      href: `/datasets/${dataset.id}`,
    })),
    ...reports.map((report) => ({
      id: `report-${report.id}`,
      type: "report" as const,
      title: report.name,
      meta: `Report · ${report.source_label}`,
      date: report.created_at,
      href: `/reports/${report.id}`,
    })),
    ...analyses.map((analysis) => {
      const detail = analysisDetails[analysis.analysis_id];
      return {
        id: `analysis-${analysis.analysis_id}`,
        type: "analysis" as const,
        title: analysis.question,
        meta: detail?.status === "completed" ? "Verified analysis" : "Analysis recorded",
        date: analysis.created_at,
        href: `/analysis/${analysis.analysis_id}`,
      };
    }),
  ];

  return events
    .filter((event) => !Number.isNaN(new Date(event.date).getTime()))
    .sort((a, b) => new Date(b.date).getTime() - new Date(a.date).getTime())
    .slice(0, 6);
}

function reportTone(status: string): StatusTone {
  if (status === "completed" || status === "published") return "verified";
  if (status === "draft") return "draft";
  if (status === "failed") return "failed";
  return "info";
}

function DashboardSkeleton() {
  return (
    <div className="mx-auto w-full max-w-[1240px] px-4 py-7 sm:px-6 lg:px-8" aria-busy="true">
      <div className="space-y-3">
        <Skeleton className="h-3 w-28" />
        <Skeleton className="h-9 w-72 max-w-full" />
        <Skeleton className="h-4 w-96 max-w-full" />
      </div>
      <div className="mt-8 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, index) => (
          <Skeleton key={index} className="h-[132px] rounded-panel" />
        ))}
      </div>
      <Skeleton className="mt-6 h-44 rounded-panel" />
      <div className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <Skeleton className="h-[340px] rounded-panel" />
        <Skeleton className="h-[340px] rounded-panel" />
      </div>
    </div>
  );
}

export default function WorkspacePage() {
  const router = useRouter();
  const [data, setData] = React.useState<DashboardData | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [reloadKey, setReloadKey] = React.useState(0);

  React.useEffect(() => {
    let alive = true;
    async function load() {
      setError(null);
      try {
        const [datasets, reports, analyses] = await Promise.all([
          api.listDatasets(),
          api.listReports(),
          api.listRecentAnalyses(6),
        ]);

        const analysisDetails: Record<string, CachedAnalysis> = {};
        const settled = await Promise.allSettled(
          analyses.map(async (entry) => {
            const detail = await api.getAnalysis(entry.analysis_id);
            return [entry.analysis_id, detail] as const;
          }),
        );
        for (const result of settled) {
          if (result.status === "fulfilled") {
            const [id, detail] = result.value;
            analysisDetails[id] = detail;
          }
        }

        const me = await api.getMe().catch(() => null);
        if (alive) {
          setData({ datasets, reports, analyses, analysisDetails, me });
        }
      } catch (caught) {
        if (!alive) return;
        setError(
          caught instanceof ApiError
            ? caught.friendlyMessage
            : "The workspace could not be loaded. Please try again.",
        );
      }
    }
    void load();
    return () => {
      alive = false;
    };
  }, [reloadKey]);

  if (!data && !error) return <DashboardSkeleton />;

  if (!data) {
    return (
      <div className="mx-auto w-full max-w-[1240px] px-4 py-7 sm:px-6 lg:px-8">
        <PageHeader
          eyebrow="Workspace overview"
          title={`${greeting()}.`}
          description="Your workspace could not be loaded right now."
        />
        <ErrorState
          className="mt-8"
          description={error}
          onRetry={() => {
            setData(null);
            setReloadKey((key) => key + 1);
          }}
        />
      </div>
    );
  }

  const currentWorkspace = data.me?.workspaces.find(
    (workspace) => workspace.id === data.me?.current_workspace_id,
  );
  const firstName = data.me?.display_name?.trim().split(/\s+/)[0];
  const readyDatasets = data.datasets.filter((dataset) => dataset.status === "ready");
  const processingDatasets = data.datasets.filter(
    (dataset) => dataset.status === "processing",
  );
  const totalRows = data.datasets.reduce((sum, dataset) => sum + dataset.row_count, 0);
  const recentDatasets = [...data.datasets]
    .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
    .slice(0, 5);
  const recentReports = [...data.reports]
    .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
    .slice(0, 4);
  const activity = buildActivity(data.datasets, data.reports, data.analyses);
  const events = buildEvents(
    data.datasets,
    data.reports,
    data.analyses,
    data.analysisDetails,
  );

  return (
    <div className="mx-auto w-full max-w-[1240px] px-4 py-7 sm:px-6 sm:py-8 lg:px-8 lg:py-9">
      <PageHeader
        eyebrow={currentWorkspace?.name ?? "Workspace overview"}
        title={`${greeting()}${firstName ? `, ${firstName}` : ""}.`}
        description="A calm view of your data, verified analyses, and the next question worth asking. AI proposes. Backend verifies. You decide."
        actions={
          <>
            <UploadDatasetButton
              onUploaded={(dataset) => router.push(`/datasets/${dataset.id}`)}
            />
            <Button
              variant="outline"
              onClick={() =>
                document.getElementById("ask-souly")?.scrollIntoView({
                  behavior: "smooth",
                  block: "center",
                })
              }
            >
              <Sparkles aria-hidden /> Ask Souly
            </Button>
          </>
        }
      />

      <section className="mt-8 animate-enter" aria-label="Workspace metrics">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <MetricCard
            label="Datasets"
            value={formatInteger(data.datasets.length)}
            detail={
              processingDatasets.length > 0
                ? `${readyDatasets.length} ready · ${processingDatasets.length} processing`
                : readyDatasets.length > 0
                  ? `${readyDatasets.length} ready to analyze`
                  : "Upload a file to begin"
            }
            icon={<Database aria-hidden />}
          />
          <MetricCard
            label="Recent analyses"
            value={formatInteger(data.analyses.length)}
            detail="Latest durable analysis records"
            icon={<MessageSquareText aria-hidden />}
          />
          <MetricCard
            label="Reports"
            value={formatInteger(data.reports.length)}
            detail={
              data.reports.length > 0
                ? "Evidence-backed documents"
                : "No reports composed yet"
            }
            icon={<FileText aria-hidden />}
          />
          <MetricCard
            label="Rows available"
            value={formatCompact(totalRows)}
            detail={`Across ${formatInteger(data.datasets.length)} dataset${data.datasets.length === 1 ? "" : "s"}`}
            icon={<Rows3 aria-hidden />}
          />
        </div>
      </section>

      <section className="mt-6 animate-enter">
        <AskSouly datasets={data.datasets} />
      </section>

      <section className="mt-5 grid min-w-0 gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <ActivityChart data={activity} />
        <Card className="min-w-0 overflow-hidden">
          <div className="flex items-center justify-between border-b border-border px-5 py-4">
            <div>
              <h2 className="text-card font-semibold text-foreground">Recent activity</h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                What changed in this workspace.
              </p>
            </div>
            <span className="text-[11px] tabular-nums text-subtle-foreground">
              {events.length} shown
            </span>
          </div>
          <ActivityFeed events={events} />
        </Card>
      </section>

      <section className="mt-5 grid min-w-0 gap-5 xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        <Card className="min-w-0 overflow-hidden">
          <div className="flex items-center justify-between gap-4 border-b border-border px-5 py-4">
            <div>
              <h2 className="text-card font-semibold text-foreground">Recent datasets</h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Your latest sources, with profiling status.
              </p>
            </div>
            <Link
              href="/datasets"
              className="flex items-center gap-1 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
            >
              View all <ArrowRight className="size-3" aria-hidden />
            </Link>
          </div>
          <RecentDatasets datasets={recentDatasets} />
        </Card>

        <Card className="min-w-0 overflow-hidden">
          <div className="flex items-start justify-between gap-4 border-b border-border px-5 py-4">
            <div>
              <h2 className="text-card font-semibold text-foreground">Recent analyses</h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Open a result to inspect its evidence.
              </p>
            </div>
            <Link
              href="/help"
              className="flex shrink-0 items-center gap-1 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
            >
              How it works <ArrowRight className="size-3" aria-hidden />
            </Link>
          </div>
          <RecentAnalyses
            analyses={data.analyses}
            details={data.analysisDetails}
            datasets={data.datasets}
          />
        </Card>
      </section>

      <section className="mt-5 animate-enter">
        <Card className="min-w-0 overflow-hidden">
          <div className="flex items-center justify-between gap-4 border-b border-border px-5 py-4">
            <div>
              <h2 className="text-card font-semibold text-foreground">Reports</h2>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Compose the analysis trail into a shareable document.
              </p>
            </div>
            <Link
              href="/reports"
              className="flex items-center gap-1 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
            >
              View all <ArrowRight className="size-3" aria-hidden />
            </Link>
          </div>
          {recentReports.length === 0 ? (
            <EmptyState
              compact
              icon={<FileText aria-hidden />}
              title="No reports yet"
              description="Reports preserve verified analyses and their evidence. Create one from a completed analysis or dashboard."
              action={
                <Link
                  href="/reports"
                  className="text-xs font-medium text-accent hover:underline"
                >
                  Go to reports
                </Link>
              }
              className="m-5"
            />
          ) : (
            <ul className="divide-y divide-border">
              {recentReports.map((report) => (
                <li key={report.id}>
                  <Link
                    href={`/reports/${report.id}`}
                    className="group grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 px-5 py-3.5 transition-colors hover:bg-surface-muted/60 sm:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_110px_auto]"
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <span className="flex size-8 shrink-0 items-center justify-center rounded-md border border-border bg-surface-raised text-subtle-foreground">
                        <FileText className="size-3.5" aria-hidden />
                      </span>
                      <span className="truncate text-[13px] font-medium text-foreground group-hover:text-accent">
                        {report.name}
                      </span>
                    </div>
                    <span className="hidden truncate text-xs text-muted-foreground sm:block">
                      {report.source_label} · {report.analysis_count} analyses
                    </span>
                    <span className="hidden text-xs text-muted-foreground sm:block">
                      {formatRelativeDate(report.created_at)}
                    </span>
                    <StatusBadge
                      status={reportTone(report.status)}
                      label={report.status.replaceAll("_", " ")}
                    />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </section>

      <footer className="mt-8 flex flex-col gap-2 border-t border-border pt-4 text-[11px] text-subtle-foreground sm:flex-row sm:items-center sm:justify-between">
        <span>AI proposes. Backend verifies. You decide.</span>
        <span>{currentWorkspace ? `${currentWorkspace.name} · ${currentWorkspace.role}` : "Souly workspace"}</span>
      </footer>
    </div>
  );
}
