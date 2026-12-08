"use client";

import type { AnalysisResultData, ResultColumn } from "@/lib/types";
import { formatDateAxisLabels, formatResultValue, formatAxisValue } from "@/lib/format";
import { formatInteger } from "@/lib/format";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Area,
  AreaChart,
  Pie,
  PieChart,
  Scatter,
  ScatterChart,
  XAxis,
  YAxis,
  ResponsiveContainer,
  Tooltip,
} from "recharts";
import {
  chartGridProps,
  chartAxisProps,
  tooltipStyle,
  tooltipItemStyle,
  tooltipLabelStyle,
  seriesColor,
} from "./chart-theme";
import { DataTable } from "@/components/ui/data-table";

/*
 * Chart views. Every view is a pure function of AnalysisResultData — the
 * already-verified result — so charts only describe, never alter, values.
 */

function toRows(result: AnalysisResultData): Record<string, unknown>[] {
  return result.rows as Record<string, unknown>[];
}

// Result columns report whole numbers as "integer" (COUNT, integer sums) and
// decimals as "numeric"; both are chartable measures.
function isNumericColumn(c: ResultColumn): boolean {
  return c.type === "numeric" || c.type === "integer";
}

function firstNumeric(result: AnalysisResultData): ResultColumn | undefined {
  return result.columns.find((c) => isNumericColumn(c));
}

function firstString(result: AnalysisResultData): ResultColumn | undefined {
  return result.columns.find((c) => c.type === "string");
}

function firstDate(result: AnalysisResultData): ResultColumn | undefined {
  return result.columns.find((c) => c.type === "date" || c.type === "datetime");
}

function isDateColumn(column: ResultColumn): boolean {
  return column.type === "date" || column.type === "datetime";
}

function dateAxisLabels(
  result: AnalysisResultData,
  column: ResultColumn,
): string[] {
  return formatDateAxisLabels(
    result.rows.map((row) => row[column.name] as string | number),
  );
}

export interface ChartViewProps {
  result: AnalysisResultData;
  datasetName?: string;
}

function SharedTooltip() {
  return (
    <Tooltip
      contentStyle={tooltipStyle}
      itemStyle={tooltipItemStyle}
      labelStyle={tooltipLabelStyle}
      cursor={{ fill: "var(--surface-muted)" }}
    />
  );
}

// ----------------------------------------------------------------- Bar
export function BarChartView({ result }: ChartViewProps) {
  const category = firstString(result) ?? firstDate(result);
  const value = firstNumeric(result);
  if (!category || !value) return <DataTable columns={result.columns} rows={result.rows} emptyMessage="No chartable columns were found — showing the result table instead." />;

  const labels = isDateColumn(category) ? dateAxisLabels(result, category) : null;
  const data = toRows(result).map((row, index) => ({
    name: labels
      ? labels[index]
      : formatAxisValue(row[category.name] as string | number),
    value: Number(row[value.name]),
  }));

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid {...chartGridProps} />
        <XAxis dataKey="name" {...chartAxisProps} />
        <YAxis {...chartAxisProps} tickFormatter={(v: number) => formatAxisValue(v)} width={52} />
        <SharedTooltip />
        <Bar dataKey="value" name={value.name} fill="var(--chart-1)" radius={[4, 4, 0, 0]} maxBarSize={48} />
      </BarChart>
    </ResponsiveContainer>
  );
}

// -------------------------------------------------------- Horizontal bar
export function HorizontalBarChartView({ result }: ChartViewProps) {
  const category = firstString(result) ?? firstDate(result);
  const value = firstNumeric(result);
  if (!category || !value) return <DataTable columns={result.columns} rows={result.rows} emptyMessage="No chartable columns were found — showing the result table instead." />;

  const labels = isDateColumn(category) ? dateAxisLabels(result, category) : null;
  const data = toRows(result)
    .map((row, index) => ({
      name: labels
        ? labels[index]
        : formatAxisValue(row[category.name] as string | number),
      value: Number(row[value.name]),
    }))
    .reverse(); // Recharts horizontal bars render bottom-up.

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} layout="vertical" margin={{ top: 8, right: 24, bottom: 0, left: 8 }}>
        <CartesianGrid {...chartGridProps} horizontal={false} />
        <XAxis type="number" {...chartAxisProps} tickFormatter={(v: number) => formatAxisValue(v)} />
        <YAxis type="category" dataKey="name" {...chartAxisProps} width={92} />
        <SharedTooltip />
        <Bar dataKey="value" name={value.name} fill="var(--chart-1)" radius={[0, 4, 4, 0]} maxBarSize={22} />
      </BarChart>
    </ResponsiveContainer>
  );
}

// ----------------------------------------------------------------- Line
export function LineChartView({ result }: ChartViewProps) {
  const date = firstDate(result);
  const category = firstString(result);
  const value = firstNumeric(result);
  const xCol = date ?? category;
  if (!xCol || !value) return <DataTable columns={result.columns} rows={result.rows} emptyMessage="No chartable columns were found — showing the result table instead." />;

  const labels = isDateColumn(xCol) ? dateAxisLabels(result, xCol) : null;
  const data = toRows(result).map((row, index) => ({
    name: labels
      ? labels[index]
      : formatAxisValue(row[xCol.name] as string | number),
    value: Number(row[value.name]),
  }));

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid {...chartGridProps} />
        <XAxis dataKey="name" {...chartAxisProps} />
        <YAxis {...chartAxisProps} tickFormatter={(v: number) => formatAxisValue(v)} width={52} />
        <SharedTooltip />
        <Line
          type="monotone"
          dataKey="value"
          name={value.name}
          stroke="var(--chart-1)"
          strokeWidth={2}
          dot={{ r: 3, fill: "var(--chart-1)" }}
          activeDot={{ r: 5 }}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

// ----------------------------------------------------------------- Area
export function AreaChartView({ result }: ChartViewProps) {
  const date = firstDate(result);
  const category = firstString(result);
  const value = firstNumeric(result);
  const xCol = date ?? category;
  if (!xCol || !value) return <DataTable columns={result.columns} rows={result.rows} emptyMessage="No chartable columns were found — showing the result table instead." />;

  const labels = isDateColumn(xCol) ? dateAxisLabels(result, xCol) : null;
  const data = toRows(result).map((row, index) => ({
    name: labels
      ? labels[index]
      : formatAxisValue(row[xCol.name] as string | number),
    value: Number(row[value.name]),
  }));

  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid {...chartGridProps} />
        <XAxis dataKey="name" {...chartAxisProps} />
        <YAxis {...chartAxisProps} tickFormatter={(v: number) => formatAxisValue(v)} width={52} />
        <SharedTooltip />
        <Area
          type="monotone"
          dataKey="value"
          name={value.name}
          stroke="var(--chart-1)"
          fill="var(--chart-1)"
          fillOpacity={0.12}
          strokeWidth={2}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}

// ------------------------------------------------------------- Pie/Donut
export function PieChartView({
  result,
  donut = false,
}: ChartViewProps & { donut?: boolean }) {
  const category = firstString(result);
  const value = firstNumeric(result);
  if (!category || !value) return <DataTable columns={result.columns} rows={result.rows} emptyMessage="No chartable columns were found — showing the result table instead." />;

  const data = toRows(result).map((row, i) => ({
    name: String(row[category.name]),
    value: Number(row[value.name]),
    color: seriesColor(i),
  }));

  return (
    <ResponsiveContainer width="100%" height="100%">
      <PieChart>
        <SharedTooltip />
        <Pie
          data={data}
          dataKey="value"
          nameKey="name"
          innerRadius={donut ? "55%" : 0}
          outerRadius="82%"
          paddingAngle={2}
          strokeWidth={0}
        >
          {data.map((entry) => (
            <Cell key={entry.name} fill={entry.color} />
          ))}
        </Pie>
      </PieChart>
    </ResponsiveContainer>
  );
}

// -------------------------------------------------------------- Scatter
export function ScatterChartView({ result }: ChartViewProps) {
  const numerics = result.columns.filter((c) => isNumericColumn(c));
  if (numerics.length < 2) return <DataTable columns={result.columns} rows={result.rows} emptyMessage="No chartable columns were found — showing the result table instead." />;
  const [x, y] = numerics;

  const data = toRows(result).map((row) => ({
    x: Number(row[x.name]),
    y: Number(row[y.name]),
  }));

  return (
    <ResponsiveContainer width="100%" height="100%">
      <ScatterChart margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid {...chartGridProps} />
        <XAxis
          type="number"
          dataKey="x"
          name={x.name}
          {...chartAxisProps}
          tickFormatter={(v: number) => formatAxisValue(v)}
        />
        <YAxis
          type="number"
          dataKey="y"
          name={y.name}
          {...chartAxisProps}
          tickFormatter={(v: number) => formatAxisValue(v)}
          width={52}
        />
        <SharedTooltip />
        <Scatter
          data={data}
          fill="var(--chart-1)"
          fillOpacity={0.65}
          isAnimationActive={false}
        />
      </ScatterChart>
    </ResponsiveContainer>
  );
}

// ------------------------------------------------------------ Histogram
export function HistogramView({ result }: ChartViewProps) {
  const numeric = firstNumeric(result);
  if (!numeric) return <DataTable columns={result.columns} rows={result.rows} emptyMessage="No chartable columns were found — showing the result table instead." />;

  const values = toRows(result)
    .map((row) => Number(row[numeric.name]))
    .filter((v) => Number.isFinite(v));
  if (values.length === 0) return <DataTable columns={result.columns} rows={result.rows} emptyMessage="No chartable columns were found — showing the result table instead." />;

  // Equal-width bins (Sturges-ish cap) — purely presentational binning.
  const binCount = Math.min(12, Math.max(5, Math.ceil(Math.sqrt(values.length))));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const width = (max - min) / binCount || 1;
  const bins = Array.from({ length: binCount }, (_, i) => ({
    name: formatAxisValue(min + i * width),
    value: 0,
  }));
  for (const v of values) {
    const idx = Math.min(binCount - 1, Math.floor((v - min) / width));
    bins[idx].value += 1;
  }

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={bins} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid {...chartGridProps} />
        <XAxis dataKey="name" {...chartAxisProps} />
        <YAxis {...chartAxisProps} allowDecimals={false} width={36} />
        <SharedTooltip />
        <Bar dataKey="value" name="Count" fill="var(--chart-2)" radius={[4, 4, 0, 0]} maxBarSize={48} />
      </BarChart>
    </ResponsiveContainer>
  );
}

// ------------------------------------------------------------------ KPI
export function KPIView({ result }: ChartViewProps) {
  const numeric = firstNumeric(result);
  const cell = numeric
    ? result.rows[0]?.[numeric.name]
    : result.rows[0]
      ? Object.values(result.rows[0])[0]
      : null;

  const display =
    cell === null || cell === undefined
      ? "—"
      : formatResultValue(cell, numeric ?? { name: "value", type: "numeric" });

  return (
    <div className="flex flex-col items-start gap-1 py-6">
      <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
        {numeric?.name ?? "Value"}
      </span>
      <span className="text-4xl font-semibold tracking-tight tabular-nums">
        {display}
      </span>
    </div>
  );
}

// ---------------------------------------------------------------- Table
export function DataTableView({ result, datasetName }: ChartViewProps) {
  return (
    <div>
      <DataTable
        columns={result.columns}
        rows={result.rows}
        emptyMessage="No matching records were found."
        caption={
          datasetName
            ? `${formatInteger(result.row_count)} rows analyzed · Source: ${datasetName}`
            : `${formatInteger(result.row_count)} rows analyzed`
        }
      />
    </div>
  );
}
