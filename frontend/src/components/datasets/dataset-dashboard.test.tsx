import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DatasetDashboard, toCsv } from "@/components/datasets/dataset-dashboard";
import type { DashboardFilter, DatasetOverviewResponse } from "@/lib/types";

const getDatasetOverview = vi.fn();
const previewDashboardWidget = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/components/charts/renderer", () => ({
  VisualizationRenderer: ({ type }: { type: string }) => <div data-testid={`chart-${type}`} />,
}));
vi.mock("@/lib/api", () => ({
  api: {
    getDatasetOverview: (...a: unknown[]) => getDatasetOverview(...a),
    previewDashboardWidget: (...a: unknown[]) => previewDashboardWidget(...a),
    createDashboard: vi.fn(),
    createDashboardWidget: vi.fn(),
  },
  ApiError: class ApiError extends Error {},
}));

const OVERVIEW: DatasetOverviewResponse = {
  dataset_id: "ds-1",
  dataset_name: "Sales",
  kpis: {
    rows: 72, columns: 7, quality_score: 96, quality_band: "good", missing_pct: 0, duplicate_pct: 0,
    detection_confidence: 0.88, dimensions: 2, measures: 3, time_columns: 1, sensitive_columns: 1, needs_review: 0,
  },
  metric_kpis: [
    { column: "*", label: "Records", aggregation: "count", value: 72, semantic_type: null },
    { column: "revenue", label: "Revenue", aggregation: "sum", value: 12345, semantic_type: "currency" },
    { column: "discount_pct", label: "Discount pct", aggregation: "avg", value: 0.06, semantic_type: "percentage" },
  ],
  quality: {
    columns: [{ name: "region", storage_type: "string", semantic_label: "Geographic", completeness_pct: 100, null_count: 0, invalid_count: 0, unique_pct: 5, outlier_count: null }],
    type_distribution: { numeric: 3, text: 3, date: 1, boolean: 0 },
    duplicate_rows: 0, duplicate_pct: 0, flags: {}, score_formula: "100 minus penalties",
  },
  slicers: [
    { column: "region", label: "Region", kind: "category", options: [{ value: "North", count: 18 }, { value: "South", count: 18 }], options_truncated: false, min: null, max: null },
  ],
  recommendations: [
    {
      id: "breakdown-region", title: "Revenue by region", kind: "breakdown", rationale: "Region has 4 values.",
      widget: { widget_type: "bar", metric: "revenue", aggregation: "sum", dimension: "region" },
      cross_filter_column: "region", drill_column: null,
    },
    {
      id: "trend", title: "Revenue over time", kind: "trend", rationale: "Monthly line.",
      widget: { widget_type: "line", metric: "revenue", aggregation: "sum", time_column: "order_date", time_granularity: "month" },
      cross_filter_column: null, drill_column: "order_date",
    },
  ],
  insights: [
    {
      id: "trend", kind: "trend", statement: "Total revenue rose 74.7% from 2024-01-01 to 2024-06-01.",
      confidence: 0.9, caveats: ["The first and last periods may be partial."], generated_by: "deterministic",
      evidence: {
        metric: "revenue", aggregation: "sum", period: "2024-01-01 – 2024-06-01", filter_context: [],
        source_columns: ["revenue", "order_date"], calculation: "(last − first) ÷ |first| × 100", values: {}, sql: "SELECT 1",
      },
    },
  ],
  filters: [], notes: [], cached: false,
};

function preview(rows: Record<string, unknown>[]) {
  return {
    analysis: {
      analysis_id: "a", status: "completed", question: "q", analysis_type: null, insights: null, summary: null, visualization: null,
      sql: { query: "select", validated: true, executed_query: "SELECT region" },
      result: { columns: [{ name: "region", type: "string" }, { name: "revenue", type: "numeric" }], rows, row_count: rows.length, truncated: false },
    },
  };
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  getDatasetOverview.mockReset().mockResolvedValue(OVERVIEW);
  previewDashboardWidget.mockReset().mockResolvedValue(preview([{ region: "North", revenue: "900" }, { region: "South", revenue: "300" }]));
});

async function renderDashboard() {
  render(<DatasetDashboard datasetId="ds-1" datasetName="Sales" />);
  await act(async () => {
    vi.advanceTimersByTime(300);
  });
  await screen.findByText("Revenue by region");
}

describe("DatasetDashboard", () => {
  it("renders KPIs, recommended charts with rationale, and evidence cards", async () => {
    await renderDashboard();
    expect(screen.getByText("Total revenue")).toBeInTheDocument();
    expect(screen.getByText("6.0%")).toBeInTheDocument(); // averaged fraction shown as a percentage
    expect(screen.getByText("Region has 4 values.")).toBeInTheDocument();
    expect(screen.getByText(/rose 74.7%/)).toBeInTheDocument();
    expect(screen.getByText("(last − first) ÷ |first| × 100")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("chart-line")).toBeInTheDocument());
  });

  it("clicking a bar cross-filters the OTHER charts and the insights, not the source chart", async () => {
    await renderDashboard();
    const north = await screen.findByRole("button", { name: /North/ });
    previewDashboardWidget.mockClear();
    getDatasetOverview.mockClear();
    fireEvent.click(north);
    await act(async () => {
      vi.advanceTimersByTime(300);
    });

    await waitFor(() => expect(previewDashboardWidget).toHaveBeenCalled());
    const calls = previewDashboardWidget.mock.calls as [string, { widget_type: string }, DashboardFilter[]][];
    const trend = calls.find(([, widget]) => widget.widget_type === "line");
    expect(trend?.[2]).toEqual([{ column: "region", operator: "in", value: ["North"] }]);
    expect(calls.find(([, widget]) => widget.widget_type === "bar")).toBeUndefined(); // source not re-queried with its own filter
    await waitFor(() =>
      expect(getDatasetOverview).toHaveBeenCalledWith("ds-1", [{ column: "region", operator: "in", value: ["North"] }]),
    );
    expect(screen.getByRole("button", { name: /Remove cross-filter region is North/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /North/, pressed: true })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Reset filters/ }));
    await waitFor(() => expect(screen.queryByRole("button", { name: /Remove cross-filter/ })).not.toBeInTheDocument());
  });

  it("category slicer applies an `in` filter to every chart", async () => {
    await renderDashboard();
    previewDashboardWidget.mockClear();
    fireEvent.click(screen.getByText("Region"));
    fireEvent.click(screen.getByRole("checkbox", { name: /South/ }));
    await waitFor(() => expect(previewDashboardWidget).toHaveBeenCalledTimes(2));
    for (const call of previewDashboardWidget.mock.calls) {
      expect(call[2]).toEqual([{ column: "region", operator: "in", value: ["South"] }]);
    }
  });
});

describe("toCsv", () => {
  it("neutralises spreadsheet formulas and quotes separators", () => {
    const csv = toCsv({
      columns: [{ name: "label", type: "string" }, { name: "v", type: "numeric" }],
      rows: [{ label: "=HYPERLINK(1)", v: "1" }, { label: "a,b", v: "-2" }],
      row_count: 2,
      truncated: false,
    });
    expect(csv.split("\n")).toEqual(["label,v", "'=HYPERLINK(1),1", '"a,b",\'-2']);
  });
});
