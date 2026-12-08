import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const apiMock = vi.hoisted(() => ({
  listDatasets: vi.fn(),
  getDatasetProfile: vi.fn(),
  previewDashboardWidget: vi.fn(),
  listDashboards: vi.fn(),
  createDashboard: vi.fn(),
  createDashboardWidget: vi.fn(),
  queryAnalysis: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  ApiError: class ApiError extends Error {
    status = 500;
    code = "INTERNAL_SERVER_ERROR";
    friendlyMessage = "Something went wrong.";
  },
}));

vi.mock("@/components/charts/chart-container", () => ({
  ChartContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

vi.mock("@/components/charts/renderer", () => ({
  VisualizationRenderer: ({ result }: { result: { rows: Record<string, unknown>[] } }) => (
    <div data-testid="verified-chart">{JSON.stringify(result.rows)}</div>
  ),
  derivedVisualizationType: () => "bar",
}));

import { ExploreWorkspace } from "@/components/explore/explore-workspace";

const dataset = {
  id: "d0000000-0000-4000-8000-000000000001",
  name: "Orders",
  original_filename: "orders.csv",
  source_type: "csv",
  row_count: 300,
  column_count: 3,
  status: "ready" as const,
  executive_summary: null,
  conclusion: null,
  kpi_source_analysis_ids: [],
  kpi_verified_value_count: 0,
  report_check: null,
  created_at: "2026-01-01T10:00:00Z",
  updated_at: "2026-01-01T10:00:00Z",
};

const profile = {
  dataset: {
    rows: 300,
    columns: 3,
    numeric_columns: 1,
    categorical_columns: 1,
    date_columns: 1,
    boolean_columns: 0,
    missing_value_count: 0,
    duplicate_row_count: 0,
    likely_measures: ["revenue"],
    likely_dimensions: ["region"],
    likely_date_columns: ["order_date"],
    likely_identifiers: [],
  },
  quality: {
    missing_values: 0,
    duplicate_rows: 0,
    duplicate_percentage: 0,
    constant_columns: [],
    high_null_columns: [],
    high_cardinality_columns: [],
    suspected_mixed_type_columns: [],
    quality_score: 100,
    quality_band: "good" as const,
  },
  column_profiles: [
    {
      name: "order_date",
      type: "date",
      role: "date" as const,
      row_count: 300,
      non_null_count: 300,
      null_count: 0,
      null_percentage: 0,
      unique_count: 300,
      unique_percentage: 100,
      sample_values: ["2026-01-01"],
    },
    {
      name: "region",
      type: "string",
      role: "categorical" as const,
      row_count: 300,
      non_null_count: 300,
      null_count: 0,
      null_percentage: 0,
      unique_count: 3,
      unique_percentage: 1,
      sample_values: ["North", "South"],
    },
    {
      name: "revenue",
      type: "integer",
      role: "likely_measure" as const,
      row_count: 300,
      non_null_count: 300,
      null_count: 0,
      null_percentage: 0,
      unique_count: 280,
      unique_percentage: 93,
      sample_values: [100, 200],
    },
  ],
  generated_at: "2026-01-01T10:01:00Z",
};

function previewResult() {
  return {
    analysis: {
      analysis_id: "a0000000-0000-4000-8000-000000000001",
      status: "completed",
      question: "Sum of revenue by order date",
      analysis_type: "trend",
      sql: {
        query: "SELECT order_date, SUM(revenue) FROM orders GROUP BY order_date",
        validated: true,
        executed_query: "SELECT order_date, SUM(revenue) FROM orders GROUP BY order_date",
      },
      result: {
        columns: [
          { name: "order_date", type: "date" },
          { name: "revenue", type: "numeric" },
        ],
        rows: [{ order_date: "2026-01-01", revenue: "900" }],
        row_count: 1,
        truncated: false,
      },
      visualization: {
        primary: {
          type: "line",
          title: "Revenue over time",
          description: null,
          x_axis: "order_date",
          y_axis: "revenue",
          series: [],
          aggregation: "sum",
          sort: "chronological",
          limit: null,
          format: "decimal",
          reason: "A date and a measure",
          confidence: 1,
        },
        alternatives: [],
      },
      insights: null,
      summary: "Revenue is 900.",
    },
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.listDatasets.mockResolvedValue([dataset]);
  apiMock.getDatasetProfile.mockResolvedValue({ dataset_id: dataset.id, profile });
  apiMock.previewDashboardWidget.mockResolvedValue(previewResult());
  apiMock.listDashboards.mockResolvedValue([]);
});

describe("Explore workspace", () => {
  it("classifies measured fields, executes a verified preview and exposes its SQL", async () => {
    render(<ExploreWorkspace initialDatasetId={dataset.id} />);

    expect(await screen.findByText("Dimensions · 2")).toBeInTheDocument();
    expect(screen.getByText("Measures · 1")).toBeInTheDocument();
    expect(screen.getAllByText("revenue").length).toBeGreaterThan(0);

    await waitFor(() =>
      expect(apiMock.previewDashboardWidget).toHaveBeenCalledWith(
        dataset.id,
        expect.objectContaining({
          widget_type: "line",
          metric: "revenue",
          aggregation: "sum",
          time_column: "order_date",
        }),
      ),
    );

    expect(await screen.findByTestId("verified-chart")).toHaveTextContent("900");
    expect(screen.getByText("Verified")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /view evidence/i }));
    expect(
      screen.getByText(/SELECT order_date, SUM\(revenue\) FROM orders GROUP BY order_date/),
    ).toBeInTheDocument();
  });
});
