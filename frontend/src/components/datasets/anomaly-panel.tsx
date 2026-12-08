"use client";

import * as React from "react";
import { Loader2, TrendingDown, TrendingUp } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type {
  AnomalyDetectionResponse,
  AnomalyGranularity,
  AnomalyMethod,
  DatasetProfileData,
} from "@/lib/types";
import { formatDate, formatInteger } from "@/lib/format";
import { Alert, EmptyState } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/select";

const NUMERIC_TYPES = new Set(["integer", "float", "numeric"]);
const DATE_TYPES = new Set(["date", "datetime"]);

/**
 * Deterministic anomaly detection over one verified numeric and date column.
 * The backend performs a read-only aggregate; this panel never mutates data and
 * labels every result as a statistical deviation rather than a business problem.
 */
export function AnomalyPanel({
  datasetId,
  profile,
}: {
  datasetId: string;
  profile: DatasetProfileData | null;
}) {
  const metrics = React.useMemo(() => {
    if (!profile) return [];
    const declared = profile.dataset.likely_measures;
    if (declared.length > 0) return declared;
    return profile.column_profiles
      .filter((column) => NUMERIC_TYPES.has(column.type))
      .map((column) => column.name);
  }, [profile]);

  const dates = React.useMemo(() => {
    if (!profile) return [];
    const declared = profile.dataset.likely_date_columns;
    if (declared.length > 0) return declared;
    return profile.column_profiles
      .filter((column) => DATE_TYPES.has(column.type))
      .map((column) => column.name);
  }, [profile]);

  const [metric, setMetric] = React.useState("");
  const [timeColumn, setTimeColumn] = React.useState("");
  const [granularity, setGranularity] = React.useState<AnomalyGranularity>("month");
  const [method, setMethod] = React.useState<AnomalyMethod>("robust_zscore");
  const [result, setResult] = React.useState<AnomalyDetectionResponse | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    setMetric(metrics[0] ?? "");
    setTimeColumn(dates[0] ?? "");
    setResult(null);
  }, [datasetId, metrics, dates]);

  if (metrics.length === 0 || dates.length === 0) {
    return (
      <EmptyState
        title="Anomaly detection needs numeric and date columns"
        description="This dataset does not have both a numeric measure and a date column. Anomalies are only calculated on a real time series."
      />
    );
  }

  async function run(event: React.FormEvent) {
    event.preventDefault();
    if (!metric || !timeColumn || loading) return;
    setLoading(true);
    setError(null);
    try {
      setResult(
        await api.detectAnomalies(datasetId, {
          metric,
          time_column: timeColumn,
          granularity,
          method,
        }),
      );
    } catch (e) {
      setError(
        e instanceof ApiError
          ? e.friendlyMessage
          : "Anomaly detection could not be completed.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <section aria-label="Anomaly detection" className="space-y-5">
      <div>
        <h2 className="text-section font-semibold">Anomaly detection</h2>
        <p className="mt-1 max-w-3xl text-[13px] leading-6 text-muted-foreground">
          Compares a metric against its own history and flags statistical
          deviations. It does not establish a cause and does not modify the
          dataset.
        </p>
      </div>

      <Card className="p-5">
        <form onSubmit={run} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <label className="text-xs font-medium text-muted-foreground">
            Metric
            <Select
              className="mt-1.5"
              value={metric}
              onChange={(event) => setMetric(event.target.value)}
            >
              {metrics.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </Select>
          </label>
          <label className="text-xs font-medium text-muted-foreground">
            Date column
            <Select
              className="mt-1.5"
              value={timeColumn}
              onChange={(event) => setTimeColumn(event.target.value)}
            >
              {dates.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </Select>
          </label>
          <label className="text-xs font-medium text-muted-foreground">
            Group by
            <Select
              className="mt-1.5"
              value={granularity}
              onChange={(event) =>
                setGranularity(event.target.value as AnomalyGranularity)
              }
            >
              <option value="day">Day</option>
              <option value="week">Week</option>
              <option value="month">Month</option>
            </Select>
          </label>
          <label className="text-xs font-medium text-muted-foreground">
            Method
            <Select
              className="mt-1.5"
              value={method}
              onChange={(event) => setMethod(event.target.value as AnomalyMethod)}
            >
              <option value="robust_zscore">Robust z-score</option>
              <option value="iqr">IQR bounds</option>
            </Select>
          </label>
          <div className="flex items-end">
            <Button type="submit" loading={loading} disabled={!metric || !timeColumn}>
              Detect anomalies
            </Button>
          </div>
        </form>
      </Card>

      {error ? <Alert tone="error">{error}</Alert> : null}

      {loading ? (
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Comparing time periods…
        </div>
      ) : null}

      {result && !loading ? (
        <div className="space-y-4">
          <Card className="p-5">
            <p className="text-[11px] font-medium uppercase tracking-[0.08em] text-subtle-foreground">
              Result
            </p>
            <p className="mt-2 text-[13px] leading-6 text-muted-foreground">
              {formatInteger(result.points_analyzed)} periods analyzed for{" "}
              <span className="font-mono text-foreground">{result.metric}</span>.
              Baseline median{" "}
              <span className="font-medium tabular-nums text-foreground">
                {result.baseline_value.toLocaleString()}
              </span>
              . Found{" "}
              <span className="font-medium text-foreground">
                {result.anomalies.length}
              </span>{" "}
              statistical {result.anomalies.length === 1 ? "deviation" : "deviations"}.
            </p>
          </Card>

          {result.anomalies.length === 0 ? (
            <EmptyState
              compact
              title="No statistical anomalies found"
              description="Every period stayed within the selected method's threshold. This is not proof that the data has no issues."
            />
          ) : (
            <ul className="space-y-3">
              {result.anomalies.map((anomaly) => (
                <li key={anomaly.period}>
                  <Card className="p-4">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="flex items-center gap-2">
                        {anomaly.direction === "above" ? (
                          <TrendingUp className="size-4 text-warning" aria-hidden />
                        ) : (
                          <TrendingDown className="size-4 text-warning" aria-hidden />
                        )}
                        <p className="text-sm font-semibold">{formatDate(anomaly.period)}</p>
                      </div>
                      <p className="font-mono text-sm tabular-nums">
                        {anomaly.observed_value.toLocaleString()}
                        <span className="ml-2 text-xs text-muted-foreground">
                          vs {anomaly.baseline_value.toLocaleString()} baseline
                        </span>
                      </p>
                    </div>
                    <p className="mt-2 text-[13px] leading-6 text-muted-foreground">
                      {anomaly.explanation}
                    </p>
                    <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-2 text-[11px]">
                      <div>
                        <dt className="text-subtle-foreground">Deviation</dt>
                        <dd className="mt-0.5 font-medium tabular-nums">
                          {anomaly.deviation > 0 ? "+" : ""}
                          {anomaly.deviation.toLocaleString()}
                          {anomaly.deviation_percentage != null
                            ? ` (${anomaly.deviation_percentage > 0 ? "+" : ""}${anomaly.deviation_percentage}%)`
                            : ""}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-subtle-foreground">Score</dt>
                        <dd className="mt-0.5 font-medium tabular-nums">{anomaly.score}</dd>
                      </div>
                      <div>
                        <dt className="text-subtle-foreground">Threshold</dt>
                        <dd className="mt-0.5 font-medium tabular-nums">{result.threshold}</dd>
                      </div>
                    </dl>
                  </Card>
                </li>
              ))}
            </ul>
          )}

          <Alert tone="warning">
            <span className="font-medium">Statistical, not causal.</span>{" "}
            {result.limitations.join(" ")}
          </Alert>
        </div>
      ) : null}
    </section>
  );
}
