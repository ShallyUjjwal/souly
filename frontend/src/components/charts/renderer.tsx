"use client";

import type { AnalysisResultData, VisualizationType } from "@/lib/types";

/**
 * Shape-based fallback when the backend sent no visualization recommendation:
 * mirrors the recommender's deterministic priority against inferred column
 * types.
 */
export function derivedVisualizationType(
  result: AnalysisResultData,
): VisualizationType {
  if (result.row_count === 1) return "kpi";
  const cols = result.columns;
  const hasDate = cols.some((c) => c.type === "date" || c.type === "datetime");
  const numericCount = cols.filter(
    (c) => c.type === "numeric" || c.type === "integer",
  ).length;
  const categoryCount = cols.filter((c) => c.type === "string").length;
  if (hasDate && numericCount >= 1) return "line";
  if (categoryCount >= 1 && numericCount >= 1) return "bar";
  if (numericCount >= 2) return "scatter";
  if (numericCount === 1) return "histogram";
  return "table";
}
import {
  BarChartView,
  HorizontalBarChartView,
  LineChartView,
  AreaChartView,
  PieChartView,
  ScatterChartView,
  HistogramView,
  KPIView,
  DataTableView,
} from "./views";

interface RendererProps {
  type: VisualizationType;
  result: AnalysisResultData;
  datasetName?: string;
}

/**
 * Maps the backend's deterministic visualization recommendation to a view.
 * `table` is always the safe fallback — a chart is never forced.
 */
export function VisualizationRenderer({ type, result, datasetName }: RendererProps) {
  switch (type) {
    case "kpi":
      return <KPIView result={result} />;
    case "bar":
      return <BarChartView result={result} datasetName={datasetName} />;
    case "horizontal_bar":
      return <HorizontalBarChartView result={result} datasetName={datasetName} />;
    case "line":
      return <LineChartView result={result} datasetName={datasetName} />;
    case "area":
      return <AreaChartView result={result} datasetName={datasetName} />;
    case "pie":
      return <PieChartView result={result} datasetName={datasetName} />;
    case "donut":
      return <PieChartView result={result} datasetName={datasetName} donut />;
    case "scatter":
      return <ScatterChartView result={result} datasetName={datasetName} />;
    case "histogram":
      return <HistogramView result={result} datasetName={datasetName} />;
    case "table":
    default:
      return <DataTableView result={result} datasetName={datasetName} />;
  }
}
