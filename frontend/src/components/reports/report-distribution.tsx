"use client";

import * as React from "react";
import {
  Check,
  Copy,
  FileDown,
  Link2,
  Loader2,
  Presentation,
  RefreshCw,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type {
  ExportFormat,
  ReportDetail,
  ReportRefreshResponse,
  ReportSchedule,
  ReportScheduleInput,
  ReportShareState,
  SharedBlock,
} from "@/lib/types";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { VisualizationRenderer, derivedVisualizationType } from "@/components/charts/renderer";
import { ChartContainer } from "@/components/charts/chart-container";
import { InsightList, flattenInsights } from "@/components/insights/insight-components";
import { DataTable } from "@/components/ui/data-table";
import { formatCompact } from "@/lib/format";
import { resultKpi } from "@/components/reports/report-components";

// --------------------------------------------------------- dropdown menu

export function DropdownMenu({
  label,
  icon,
  items,
  disabled,
}: {
  label: string;
  icon: React.ReactNode;
  items: { label: string; icon?: React.ReactNode; onSelect: () => void }[];
  disabled?: boolean;
}) {
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!open) return;
    function onDoc(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, [open]);

  return (
    <div className="relative" ref={ref}>
      <Button variant="outline" size="sm" onClick={() => setOpen((v) => !v)} disabled={disabled} aria-expanded={open}>
        {icon}
        {label}
      </Button>
      {open ? (
        <div
          role="menu"
          className="absolute right-0 z-40 mt-1 w-52 overflow-hidden rounded-xl border border-border bg-surface py-1 shadow-lg"
        >
          {items.map((item) => (
            <button
              key={item.label}
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                item.onSelect();
              }}
              className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-foreground transition-colors hover:bg-surface-muted"
            >
              {item.icon}
              {item.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

// ----------------------------------------------------------- export flow

class DownloadError extends Error {}

/** Used only if the server sent no filename: "<report name>.<format>". */
export function fallbackExportName(name: string, format: ExportFormat): string {
  const stem = name
    .replace(/[^\p{L}\p{N}_.-]+/gu, "-")
    .replace(/-{2,}/g, "-")
    .replace(/^[-._]+|[-._]+$/g, "")
    .slice(0, 80);
  return `${stem || "report"}.${format}`;
}

export function ExportMenu({
  report,
  onDone,
}: {
  report: ReportDetail;
  onDone: (message: string) => void;
}) {
  const [busyFormat, setBusyFormat] = React.useState<ExportFormat | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  async function runExport(format: ExportFormat) {
    if (busyFormat) return;
    setBusyFormat(format);
    setError(null);
    try {
      const record = await api.exportReport(report.id, format);
      if (record.status !== "completed") {
        throw new Error(record.error_message ?? "The export could not be generated.");
      }
      // Fetch the file with the same workspace/auth context as every other
      // call, so a failed download shows an error instead of saving an error
      // page, and the file keeps the server's report-based name.
      let file: { blob: Blob; filename: string | null };
      try {
        file = await api.downloadReportExport(report.id, record.id);
      } catch (e) {
        const reason = e instanceof ApiError ? e.friendlyMessage : "The download failed.";
        throw new DownloadError(`The export was generated but could not be downloaded. ${reason} Try exporting again.`);
      }
      const url = URL.createObjectURL(file.blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = file.filename ?? fallbackExportName(report.name, format);
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      onDone(
        format === "pdf"
          ? "PDF generated successfully. Your download has started."
          : "PowerPoint generated successfully. Your download has started.",
      );
    } catch (e) {
      setError(
        e instanceof DownloadError
          ? e.message
          : e instanceof ApiError
            ? e.friendlyMessage
            : "The export could not be generated.",
      );
    } finally {
      setBusyFormat(null);
    }
  }

  return (
    <div className="flex items-center gap-2">
      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
      <DropdownMenu
        label={busyFormat ? "Generating…" : "Export"}
        icon={busyFormat ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <FileDown aria-hidden />}
        disabled={busyFormat !== null}
        items={[
          {
            label: busyFormat === "pdf" ? "Generating PDF…" : "Export PDF",
            icon: busyFormat === "pdf" ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <FileDown className="size-3.5" aria-hidden />,
            onSelect: () => void runExport("pdf"),
          },
          {
            label: busyFormat === "pptx" ? "Generating PowerPoint…" : "Export PowerPoint",
            icon: busyFormat === "pptx" ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <Presentation className="size-3.5" aria-hidden />,
            onSelect: () => void runExport("pptx"),
          },
        ]}
      />
    </div>
  );
}

// ------------------------------------------------------------ share flow

export function ShareDialog({
  report,
  onClose,
}: {
  report: ReportDetail;
  onClose: () => void;
}) {
  const [state, setState] = React.useState<ReportShareState | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [copied, setCopied] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    api
      .getReportShare(report.id)
      .then((s) => alive && setState(s))
      .catch(() => alive && setState({ status: "none", url: null, created_at: null, revoked_at: null }));
    return () => {
      alive = false;
    };
  }, [report.id]);

  async function createLink() {
    setBusy(true);
    setError(null);
    try {
      setState(await api.createReportShare(report.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The link couldn't be created.");
    } finally {
      setBusy(false);
    }
  }

  async function disableLink() {
    setBusy(true);
    setError(null);
    try {
      setState(await api.revokeReportShare(report.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The link couldn't be disabled.");
    } finally {
      setBusy(false);
    }
  }

  async function copyLink() {
    if (!state?.url) return;
    try {
      await navigator.clipboard.writeText(state.url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Couldn't access the clipboard. Copy the URL manually.");
    }
  }

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Share report">
      <div className="absolute inset-0 bg-foreground/20" onClick={onClose} />
      <div className="absolute left-1/2 top-1/2 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-surface p-5 shadow-xl">
        <h2 className="text-sm font-semibold tracking-tight">Share Report</h2>
        <p className="mt-0.5 text-xs text-muted-foreground">{report.name}</p>

        {state === null ? (
          <p className="mt-4 text-sm text-muted-foreground">Loading…</p>
        ) : state.status === "active" && state.url ? (
          <div className="mt-4">
            <p className="text-sm">Anyone with the link can view this report.</p>
            <div className="mt-2 flex items-center gap-2 rounded-lg border border-border bg-surface-muted/50 px-3 py-2">
              <Link2 className="size-3.5 shrink-0 text-subtle-foreground" aria-hidden />
              <span className="min-w-0 flex-1 truncate text-xs" data-testid="share-url">
                {state.url}
              </span>
            </div>
            <div className="mt-3 flex gap-2">
              <Button size="sm" variant="outline" onClick={() => void copyLink()}>
                {copied ? <Check className="size-3.5" aria-hidden /> : <Copy className="size-3.5" aria-hidden />}
                {copied ? "Copied" : "Copy Link"}
              </Button>
              <Button size="sm" variant="ghost" className="text-destructive" onClick={() => void disableLink()} disabled={busy}>
                Disable Link
              </Button>
            </div>
          </div>
        ) : (
          <div className="mt-4">
            <p className="text-sm text-muted-foreground">
              This report is private. Create a link to let anyone view it — you can disable the link at any time.
            </p>
            <Button size="sm" className="mt-3" onClick={() => void createLink()} disabled={busy}>
              {busy ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <Link2 className="size-3.5" aria-hidden />}
              Create Link
            </Button>
          </div>
        )}
        {error ? (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <div className="mt-5 flex justify-end">
          <Button variant="ghost" size="sm" onClick={onClose}>
            Done
          </Button>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------- refresh flow

/** Confirm → run → per-analysis results. Refresh re-runs the report's
 * analyses through the verified pipeline; failures keep previous results. */
export function RefreshDialog({
  reportId,
  onClose,
  onDone,
}: {
  reportId: string;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const [running, setRunning] = React.useState(false);
  const [result, setResult] = React.useState<ReportRefreshResponse | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  async function runRefresh() {
    setRunning(true);
    setError(null);
    try {
      const res = await api.refreshReport(reportId);
      setResult(res);
      onDone(
        res.failed_count === 0
          ? `Report refreshed — ${res.updated_count} analysis${res.updated_count === 1 ? "" : "es"} updated.`
          : `Report refresh completed with issues — ${res.updated_count} updated, ${res.failed_count} failed.`,
      );
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The report couldn't be refreshed.");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Refresh report">
      <div className="absolute inset-0 bg-foreground/20" onClick={() => !running && onClose()} />
      <div className="absolute left-1/2 top-1/2 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-surface p-5 shadow-xl">
        <h2 className="text-sm font-semibold tracking-tight">Refresh Report?</h2>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
          This will rerun the report&apos;s analyses using the current source data
          through Souly&apos;s verified pipeline. Results that can&apos;t be
          regenerated keep their previous verified values.
        </p>
        {running ? (
          <p className="mt-4 flex items-center gap-2 text-sm" role="status">
            <Loader2 className="size-4 animate-spin" aria-hidden /> Refreshing report…
          </p>
        ) : null}
        {result ? (
          <ul className="mt-4 max-h-48 space-y-1 overflow-auto" aria-label="Refresh results">
            {result.results.map((item) => (
              <li key={item.analysis_id} className="flex items-start gap-2 text-xs">
                {item.status === "updated" ? (
                  <Check className="mt-0.5 size-3.5 shrink-0 text-success" aria-hidden />
                ) : (
                  <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-destructive" aria-hidden />
                )}
                <span className="min-w-0 flex-1 truncate">{item.question}</span>
                <span className={cn("shrink-0", item.status === "updated" ? "text-success" : "text-destructive")}>
                  {item.status}
                  {item.error ? ` — ${item.error}` : ""}
                </span>
              </li>
            ))}
          </ul>
        ) : null}
        {error ? (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose} disabled={running}>
            {result || error ? "Close" : "Cancel"}
          </Button>
          {!result && !error ? (
            <Button size="sm" onClick={() => void runRefresh()} disabled={running}>
              {running ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <RefreshCw className="size-3.5" aria-hidden />}
              Refresh
            </Button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

// --------------------------------------------------------- schedule flow

const DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function ScheduleDialog({ report, onClose }: { report: ReportDetail; onClose: () => void }) {
  const [schedules, setSchedules] = React.useState<ReportSchedule[] | null>(null);
  const [frequency, setFrequency] = React.useState<ReportScheduleInput["frequency"]>("weekly");
  const [dayOfWeek, setDayOfWeek] = React.useState(0);
  const [timeOfDay, setTimeOfDay] = React.useState("09:00");
  const [email, setEmail] = React.useState("");
  const [attachPdf, setAttachPdf] = React.useState(true);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    api
      .listReportSchedules(report.id)
      .then((list) => alive && setSchedules(list))
      .catch(() => alive && setSchedules([]));
    return () => {
      alive = false;
    };
  }, [report.id]);

  async function saveSchedule() {
    setBusy(true);
    setError(null);
    const input = {
      frequency: frequency as ReportScheduleInput["frequency"],
      time_of_day: timeOfDay,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
      recipient_email: email.trim(),
      day_of_week: frequency === "weekly" ? dayOfWeek : null,
      refresh_before_send: true,
      attach_pdf: attachPdf,
    };
    try {
      await api.createReportSchedule(report.id, input);
      setSchedules(await api.listReportSchedules(report.id));
      setEmail("");
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The schedule couldn't be saved.");
    } finally {
      setBusy(false);
    }
  }

  async function toggleSchedule(schedule: ReportSchedule) {
    setBusy(true);
    try {
      await api.updateReportSchedule(report.id, schedule.id, { enabled: !schedule.enabled });
      setSchedules(await api.listReportSchedules(report.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The schedule couldn't be updated.");
    } finally {
      setBusy(false);
    }
  }

  async function removeSchedule(schedule: ReportSchedule) {
    setBusy(true);
    try {
      await api.deleteReportSchedule(report.id, schedule.id);
      setSchedules(await api.listReportSchedules(report.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.friendlyMessage : "The schedule couldn't be deleted.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Report schedule">
      <div className="absolute inset-0 bg-foreground/20" onClick={onClose} />
      <div className="absolute left-1/2 top-1/2 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-surface p-5 shadow-xl">
        <h2 className="text-sm font-semibold tracking-tight">Report Schedule</h2>
        <p className="mt-0.5 text-xs text-muted-foreground">
          {report.name} — email the report automatically. Requires email delivery
          to be configured on the server.
        </p>

        {schedules && schedules.length > 0 ? (
          <ul className="mt-3 space-y-1" aria-label="Existing schedules">
            {schedules.map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-2">
                <div className="min-w-0">
                  <p className="truncate text-sm">
                    {s.frequency} at {s.time_of_day} · {s.recipient_email}
                  </p>
                  <p className="text-[11px] text-subtle-foreground">
                    {s.enabled ? `Active — next run ${s.next_run_at ? new Date(s.next_run_at).toLocaleString() : "pending"}` : "Disabled"}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <Button variant="ghost" size="sm" onClick={() => void toggleSchedule(s)} disabled={busy}>
                    {s.enabled ? "Disable" : "Enable"}
                  </Button>
                  <button
                    type="button"
                    aria-label="Delete schedule"
                    onClick={() => void removeSchedule(s)}
                    className="rounded p-1 text-subtle-foreground hover:text-destructive"
                  >
                    <Trash2 className="size-3.5" aria-hidden />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        ) : null}

        <div className="mt-4 space-y-3">
          <div className="flex gap-3">
            <label className="flex-1 text-xs text-muted-foreground">
              Frequency
              <select
                value={frequency}
                onChange={(e) => setFrequency(e.target.value as ReportScheduleInput["frequency"])}
                className="mt-1 w-full rounded-lg border border-border bg-surface px-2 py-1.5 text-sm text-foreground outline-none focus:border-border-strong"
              >
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly (1st–28th)</option>
              </select>
            </label>
            {frequency === "weekly" ? (
              <label className="flex-1 text-xs text-muted-foreground">
                Day
                <select
                  value={dayOfWeek}
                  onChange={(e) => setDayOfWeek(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-2 py-1.5 text-sm text-foreground outline-none focus:border-border-strong"
                >
                  {DAY_NAMES.map((name, i) => (
                    <option key={name} value={i}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            <label className="flex-1 text-xs text-muted-foreground">
              Time
              <input
                type="time"
                value={timeOfDay}
                onChange={(e) => setTimeOfDay(e.target.value)}
                className="mt-1 w-full rounded-lg border border-border bg-surface px-2 py-1.5 text-sm outline-none focus:border-border-strong"
              />
            </label>
          </div>
          <label className="block text-xs text-muted-foreground">
            Send to
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@company.com"
              className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-sm outline-none focus:border-border-strong"
            />
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={attachPdf} onChange={(e) => setAttachPdf(e.target.checked)} />
            Attach PDF
          </label>
        </div>
        {error ? (
          <p role="alert" className="mt-3 text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose}>
            Done
          </Button>
          <Button size="sm" onClick={() => void saveSchedule()} disabled={busy || !email.trim()}>
            {busy ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
            Save Schedule
          </Button>
        </div>
      </div>
    </div>
  );
}

// ------------------------------------------------- shared report renderer

const SHARED_TYPE_LABELS: Record<string, string> = {
  title: "Title",
  text: "Text",
  kpi: "KPI",
  chart: "Chart",
  table: "Table",
  insight: "Insight",
  possible_driver: "Possible driver",
  analysis: "Analysis",
  divider: "Divider",
};

/** The public shared report's block renderer — presentation only. */
export function SharedBlockView({ block }: { block: SharedBlock }) {
  const analysis = block.analysis;

  if (block.block_type === "divider") {
    return <hr className="border-border" />;
  }
  if (block.block_type === "title") {
    return <h2 className="text-lg font-semibold tracking-tight">{String(block.content?.text ?? "")}</h2>;
  }
  if (block.block_type === "text") {
    const body = String(block.content?.body ?? "");
    if (block.content?.variant === "executive_summary") {
      return <p className="rounded-xl border border-border bg-surface-muted/40 p-4 text-sm leading-relaxed">{body}</p>;
    }
    return <p className="text-sm leading-relaxed text-foreground">{body}</p>;
  }

  const unavailable = !block.analysis_available || !analysis;
  return (
    <div className="flex h-full min-w-0 flex-col overflow-hidden rounded-xl border border-border">
      <div className="border-b border-border px-4 py-2.5">
        <p className="truncate text-sm font-medium">{block.title ?? analysis?.question ?? "Analysis"}</p>
        <p className="mt-0.5 flex items-center gap-1 text-[11px] text-success">
          <Check className="size-3" aria-hidden />
          Verified analysis
        </p>
      </div>
      <div className="min-h-0 flex-1 overflow-auto p-4">
        {unavailable ? (
          <p className="text-sm text-muted-foreground">Analysis unavailable</p>
        ) : block.block_type === "kpi" ? (
          <SharedKpi analysis={analysis} metric={block.kpi_metric ?? null} />
        ) : block.block_type === "insight" || block.block_type === "possible_driver" ? (
          <SharedInsights analysis={analysis} driversOnly={block.block_type === "possible_driver"} />
        ) : analysis?.result ? (
          block.block_type === "table" ? (
            <DataTable
              columns={analysis.result.columns}
              rows={analysis.result.rows}
              truncated={analysis.result.truncated}
              caption={`${formatCompact(analysis.result.row_count)} rows`}
            />
          ) : (
            <ChartContainer title={undefined} description={undefined} source={undefined} minHeight={160}>
              <VisualizationRenderer
                type={analysis.visualization?.primary.type ?? derivedVisualizationType(analysis.result)}
                result={analysis.result}
              />
            </ChartContainer>
          )
        ) : (
          <p className="text-sm text-muted-foreground">This analysis produced no result rows.</p>
        )}
      </div>
      <p className="border-t border-border px-4 py-1.5 text-[11px] text-subtle-foreground">
        {SHARED_TYPE_LABELS[block.block_type] ?? block.block_type}
      </p>
    </div>
  );
}

function SharedKpi({
  analysis,
  metric,
}: {
  analysis: NonNullable<SharedBlock["analysis"]>;
  metric: string | null;
}) {
  // Same rule as the builder: the author's chosen metric, or the only numeric
  // measure; several measures and no choice means no value is guessed.
  const kpi = resultKpi(analysis.result, metric);
  const display = kpi ? (typeof kpi.value === "number" ? formatCompact(kpi.value) : kpi.value) : "—";
  return (
    <div className="flex h-full flex-col justify-center">
      <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
        {kpi ? kpi.label : "Value"}
      </span>
      <span className="mt-1 truncate text-3xl font-semibold tracking-tight tabular-nums">{display}</span>
      <p className="mt-1 truncate text-xs text-muted-foreground">{analysis.question}</p>
    </div>
  );
}

function SharedInsights({
  analysis,
  driversOnly,
}: {
  analysis: NonNullable<SharedBlock["analysis"]>;
  driversOnly: boolean;
}) {
  const all = flattenInsights(analysis.insights);
  const items = driversOnly ? all.filter((i) => i.type === "possible_driver") : all.filter((i) => i.type !== "possible_driver");
  if (items.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No {driversOnly ? "possible drivers" : "insights"} were generated for this analysis.
      </p>
    );
  }
  return <InsightList insights={items.slice(0, 3)} title={undefined} />;
}
