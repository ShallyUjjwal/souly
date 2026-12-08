import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import {
  AddToBoardDialog,
  BoardItem,
  DashboardCard,
  DashboardEmptyState,
} from "@/components/dashboards/dashboard-components";
import type { DashboardItemDetail, DashboardSummary } from "@/lib/types";

// ResponsiveContainer measures layout; jsdom can't. Render children directly.
vi.mock("recharts", async (importOriginal) => {
  const mod = await importOriginal<typeof import("recharts")>();
  return {
    ...mod,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div data-testid="responsive-container">{children}</div>
    ),
  };
});

const addDashboardItemMock = vi.fn();
const listDashboardsMock = vi.fn();
const createDashboardMock = vi.fn();

vi.mock("@/lib/api", () => ({
  api: {
    listDashboards: (...a: unknown[]) => listDashboardsMock(...a),
    createDashboard: (...a: unknown[]) => createDashboardMock(...a),
    addDashboardItem: (...a: unknown[]) => addDashboardItemMock(...a),
  },
}));

function boardItem(partial: Partial<DashboardItemDetail>): DashboardItemDetail {
  return {
    id: "item-1",
    dashboard_id: "board-1",
    analysis_id: "an-1",
    item_type: "chart",
    title: null,
    position_x: 0,
    position_y: 0,
    width: 6,
    height: 4,
    configuration: null,
    created_at: "",
    updated_at: "",
    analysis: {
      analysis_id: "an-1",
      status: "completed",
      question: "What is total revenue?",
      analysis_type: "kpi",
      sql: null,
      result: {
        columns: [{ name: "total_revenue", type: "numeric" }],
        rows: [{ total_revenue: "750" }],
        row_count: 1,
        truncated: false,
      },
      visualization: null,
      insights: null,
      summary: "Total revenue is 750.",
    },
    ...partial,
  };
}

describe("DashboardCard", () => {
  it("shows name, description, and item count", () => {
    const summary: DashboardSummary = {
      id: "b1",
      dataset_id: "ds-1",
      name: "Revenue Overview",
      description: "Executive view",
      item_count: 3,
      created_at: "",
      updated_at: "",
    };
    render(<DashboardCard dashboard={summary} />);
    expect(screen.getByText("Revenue Overview")).toBeInTheDocument();
    expect(screen.getByText("Executive view")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
  });
});

describe("BoardItem", () => {
  it("renders a KPI item from the verified result (presentation only)", () => {
    render(
      <BoardItem
        item={boardItem({ item_type: "kpi", title: "Revenue KPI" })}
        editMode={false}
      />,
    );
    expect(screen.getByText("750")).toBeInTheDocument();
    expect(screen.getByText("Verified analysis")).toBeInTheDocument();
    // Presentation mode links to the analysis instead of edit controls.
    expect(screen.getByText("Open analysis")).toHaveAttribute("href", "/analysis/an-1");
  });

  it("renders a chart item with the existing visualization renderer", () => {
    render(
      <BoardItem
        item={boardItem({
          item_type: "chart",
          analysis: {
            analysis_id: "an-2",
            status: "completed",
            question: "Revenue by region",
            analysis_type: "aggregation",
            sql: null,
            result: {
              columns: [
                { name: "region", type: "string" },
                { name: "revenue", type: "numeric" },
              ],
              rows: [
                { region: "North", revenue: "250" },
                { region: "South", revenue: "320" },
              ],
              row_count: 2,
              truncated: false,
            },
            visualization: null,
            insights: null,
            summary: null,
          },
        })}
        editMode={false}
      />,
    );
    // Chart view chosen (Recharts surface), not the table fallback.
    expect(screen.getByTestId("responsive-container")).toBeInTheDocument();
  });

  it("renders a table item with truncation notice", () => {
    render(
      <BoardItem
        item={boardItem({
          item_type: "table",
          analysis: {
            analysis_id: "an-3",
            status: "completed",
            question: "All rows",
            analysis_type: "exploratory",
            sql: null,
            result: {
              columns: [{ name: "id", type: "integer" }],
              rows: [{ id: 1 }, { id: 2 }],
              row_count: 2,
              truncated: true,
            },
            visualization: null,
            insights: null,
            summary: null,
          },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByText(/Showing a limited result set/i)).toBeInTheDocument();
  });

  it("renders an insight item with possible-driver limitations", () => {
    render(
      <BoardItem
        item={boardItem({
          item_type: "insight",
          analysis: {
            analysis_id: "an-4",
            status: "completed",
            question: "Why?",
            analysis_type: "driver_analysis",
            sql: null,
            result: null,
            visualization: null,
            insights: {
              summary: "",
              generated: true,
              key_insights: [
                {
                  type: "fact",
                  title: "Fact",
                  statement: "Revenue is 750.",
                  evidence: { columns: [], values: {}, calculation: null },
                  confidence: 0.9,
                  limitations: [],
                },
              ],
              possible_drivers: [
                {
                  type: "possible_driver",
                  title: "Driver",
                  statement: "May be associated with churn.",
                  evidence: { columns: [], values: {}, calculation: null },
                  confidence: 0.6,
                  limitations: ["This is an observed association, not a proven cause."],
                },
              ],
              suggested_analyses: [],
              limitations: [],
            },
            summary: null,
          },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByText("Revenue is 750.")).toBeInTheDocument();
    expect(screen.getByText(/observed association, not a proven cause/i)).toBeInTheDocument();
  });

  it("uses the persisted widget type for the chart renderer", () => {
    render(
      <BoardItem
        item={boardItem({
          item_type: "chart",
          configuration: {
            widget: {
              widget_type: "pie",
              metric: "revenue",
              aggregation: "sum",
              dimension: "region",
            },
          },
          analysis: {
            analysis_id: "an-pie",
            status: "completed",
            question: "Revenue by region",
            analysis_type: "aggregation",
            sql: null,
            result: {
              columns: [
                { name: "region", type: "string" },
                { name: "revenue", type: "numeric" },
              ],
              rows: [
                { region: "North", revenue: "250" },
                { region: "South", revenue: "320" },
              ],
              row_count: 2,
              truncated: false,
            },
            visualization: null,
            insights: null,
            summary: null,
          },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByTestId("responsive-container")).toBeInTheDocument();
    expect(screen.getByText("sum of revenue")).toBeInTheDocument();
  });

  it("shows edit controls only in edit mode", () => {
    const { rerender } = render(
      <BoardItem item={boardItem({})} editMode />,
    );
    expect(screen.getByLabelText("Remove from board")).toBeInTheDocument();
    rerender(<BoardItem item={boardItem({})} editMode={false} />);
    expect(screen.queryByLabelText("Remove from board")).not.toBeInTheDocument();
  });
});

describe("DashboardEmptyState", () => {
  it("shows guidance without fake charts", () => {
    render(<DashboardEmptyState />);
    expect(screen.getByText("This board is empty")).toBeInTheDocument();
    expect(screen.getByText(/Add verified analyses/i)).toBeInTheDocument();
    expect(screen.queryByTestId("responsive-container")).not.toBeInTheDocument();
  });

  it("exposes the three creation modes", () => {
    const generate = vi.fn();
    const addWidget = vi.fn();
    const template = vi.fn();
    render(
      <DashboardEmptyState
        onGenerate={generate}
        onAddWidget={addWidget}
        onTemplate={template}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Generate with AI/i }));
    fireEvent.click(screen.getByRole("button", { name: /Add widget/i }));
    fireEvent.click(screen.getByRole("button", { name: /Use a template/i }));
    expect(generate).toHaveBeenCalledTimes(1);
    expect(addWidget).toHaveBeenCalledTimes(1);
    expect(template).toHaveBeenCalledTimes(1);
  });
});

describe("AddToBoardDialog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("lists boards for the dataset and adds the analysis to the chosen board", async () => {
    listDashboardsMock.mockResolvedValue([
      { id: "b1", dataset_id: "ds-1", name: "Revenue Dashboard", description: null, item_count: 0, created_at: "", updated_at: "" },
      { id: "b2", dataset_id: "ds-1", name: "Sales Overview", description: null, item_count: 2, created_at: "", updated_at: "" },
    ]);
    addDashboardItemMock.mockResolvedValue({ id: "item-9" });

    render(<AddToBoardDialog datasetId="ds-1" analysisId="an-1" onAdded={vi.fn()} onClose={vi.fn()} />);

    await waitFor(() => expect(screen.getByText("Sales Overview")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await waitFor(() =>
      expect(addDashboardItemMock).toHaveBeenCalledWith("b1", {
        analysis_id: "an-1",
        item_type: "chart",
        width: 6,
        height: 4,
      }),
    );
  });

  it("can create a new board inline, then adds the analysis to it", async () => {
    listDashboardsMock.mockResolvedValue([]);
    createDashboardMock.mockResolvedValue({
      id: "b-new",
      dataset_id: "ds-1",
      name: "Q3 Executive Dashboard",
      description: null,
      item_count: 0,
      created_at: "",
      updated_at: "",
    });
    addDashboardItemMock.mockResolvedValue({ id: "item-9" });

    const onAdded = vi.fn();
    render(<AddToBoardDialog datasetId="ds-1" analysisId="an-1" onAdded={onAdded} onClose={vi.fn()} />);

    await waitFor(() => expect(screen.getByText(/No boards for this dataset yet/i)).toBeInTheDocument());
    fireEvent.click(screen.getByText("Create New Board"));
    fireEvent.change(screen.getByLabelText("New board name"), {
      target: { value: "Q3 Executive Dashboard" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    await waitFor(() =>
      expect(createDashboardMock).toHaveBeenCalledWith({
        dataset_id: "ds-1",
        name: "Q3 Executive Dashboard",
      }),
    );
    await waitFor(() => expect(onAdded).toHaveBeenCalledWith("Q3 Executive Dashboard"));
  });

  it("surfaces the dataset-mismatch error from the backend", async () => {
    listDashboardsMock.mockResolvedValue([
      { id: "b1", dataset_id: "ds-1", name: "Board", description: null, item_count: 0, created_at: "", updated_at: "" },
    ]);
    addDashboardItemMock.mockRejectedValue(
      new Error(
        "This analysis belongs to a different dataset, so it can't be added to this dashboard.",
      ),
    );

    render(<AddToBoardDialog datasetId="ds-1" analysisId="an-1" onAdded={vi.fn()} onClose={vi.fn()} />);
    await waitFor(() => expect(screen.getByText("Board")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Add" }));

    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(/different dataset/i),
    );
  });
});
