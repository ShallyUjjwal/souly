import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";

const pushMock = vi.fn();

/** Hoisted so the vi.mock factory and the test body share one class. */
const { FakeApiError } = vi.hoisted(() => {
  class FE extends Error {
    constructor(
      public status: number,
      public code: string,
      message: string,
      public details?: unknown,
    ) {
      super(message);
    }
    get friendlyMessage() {
      return this.message;
    }
  }
  return { FakeApiError: FE };
});

const apiMock = vi.hoisted(() => ({
  listDataModels: vi.fn(),
  listDatasets: vi.fn(),
  createDataModel: vi.fn(),
  deleteDataModel: vi.fn(),
  getDataModel: vi.fn(),
  getDataModelGraph: vi.fn(),
  detectRelationships: vi.fn(),
  createRelationship: vi.fn(),
  updateRelationship: vi.fn(),
  deleteRelationship: vi.fn(),
  previewDerivedDataset: vi.fn(),
  createDerivedDataset: vi.fn(),
  analyzeModel: vi.fn(),
  addDataModelTable: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
  useParams: () => ({ modelId: "m-1" }),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  ApiError: FakeApiError,
}));

import DataModelsPage from "@/app/models/page";
import DataModelDetailPage from "@/app/models/[modelId]/page";
import { ModelGraph } from "@/components/models/model-graph";
import type { DataModelGraph, DataModelSummary, DetectionSuggestion } from "@/lib/types";

const summary: DataModelSummary = {
  id: "m-1",
  name: "Sales Model",
  description: null,
  table_count: 3,
  relationship_count: 2,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const datasets = [
  {
    dataset_id: "ds-1",
    name: "Customers",
    table_name: "souly_dataset_c",
    row_count: 5,
    status: "ready",
    columns: [
      { column_name: "customer_id", detected_type: "integer", nullable: false, unique_count: 5, null_count: 0 },
      { column_name: "region", detected_type: "string", nullable: false, unique_count: 3, null_count: 0 },
    ],
  },
  {
    dataset_id: "ds-2",
    name: "Orders",
    table_name: "souly_dataset_o",
    row_count: 6,
    status: "ready",
    columns: [
      { column_name: "order_id", detected_type: "integer", nullable: false, unique_count: 6, null_count: 0 },
      { column_name: "customer_id", detected_type: "integer", nullable: false, unique_count: 3, null_count: 0 },
      { column_name: "revenue", detected_type: "float", nullable: false, unique_count: 5, null_count: 0 },
    ],
  },
];

const detail = {
  id: "m-1",
  name: "Sales Model",
  description: null,
  tables: datasets.map((d) => ({
    id: `t-${d.dataset_id}`,
    dataset_id: d.dataset_id,
    alias: null,
    role: null,
    created_at: "2026-01-01T00:00:00Z",
  })),
  relationships: [
    {
      id: "r-1",
      source_dataset_id: "ds-2",
      source_column_name: "customer_id",
      target_dataset_id: "ds-1",
      target_column_name: "customer_id",
      status: "accepted",
      relationship_type: "many_to_one",
      join_type: "left",
      confidence: null,
      reasons: null,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    },
  ],
  dataset_summaries: datasets,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const graph: DataModelGraph = {
  data_model_id: "m-1",
  tables: datasets.map((d) => ({
    dataset_id: d.dataset_id,
    name: d.name,
    table_name: d.table_name,
    role: null,
    row_count: d.row_count,
    columns: d.columns,
  })),
  relationships: [
    {
      relationship_id: "r-1",
      source_dataset_id: "ds-2",
      source_table: "Orders",
      source_column: "customer_id",
      target_dataset_id: "ds-1",
      target_table: "Customers",
      target_column: "customer_id",
      relationship_type: "many_to_one",
      join_type: "left",
      status: "accepted",
    },
  ],
};

const suggestion: DetectionSuggestion = {
  source_dataset_id: "ds-2",
  source_table: "Orders",
  source_column: "customer_id",
  target_dataset_id: "ds-1",
  target_table: "Customers",
  target_column: "customer_id",
  relationship_type: "many_to_one",
  join_type: "left",
  confidence: 0.96,
  reasons: ["Matching column names", "High value overlap (100%)", "Target column values are unique"],
};

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.getDataModel.mockResolvedValue(detail);
  apiMock.getDataModelGraph.mockResolvedValue(graph);
});

/** Renders the detail page and waits for the model to finish loading. */
async function renderDetail() {
  render(<DataModelDetailPage />);
  await waitFor(() => screen.getByText("Sales Model"));
}

describe("data models list page", () => {
  it("renders models with counts and an empty state", async () => {
    apiMock.listDataModels.mockResolvedValue([summary]);
    render(<DataModelsPage />);
    await waitFor(() => screen.getByText("Sales Model"));
    expect(screen.getByText(/3 tables · 2 relationships/)).toBeTruthy();
  });

  it("shows the empty state when there are no models", async () => {
    apiMock.listDataModels.mockResolvedValue([]);
    render(<DataModelsPage />);
    await waitFor(() => screen.getByText("No data models yet"));
    expect(
      screen.getByText(/Analyzing a single table needs no model/i),
    ).toBeTruthy();
  });

  it("creates a model with selected datasets and navigates to it", async () => {
    apiMock.listDataModels.mockResolvedValue([]);
    apiMock.listDatasets.mockResolvedValue([
      { id: "ds-1", name: "Customers", row_count: 5, column_count: 3, status: "ready" },
      { id: "ds-2", name: "Orders", row_count: 6, column_count: 5, status: "ready" },
    ]);
    apiMock.createDataModel.mockResolvedValue(detail);
    render(<DataModelsPage />);

    fireEvent.click(screen.getByRole("button", { name: /new model/i }));
    await waitFor(() => expect(apiMock.listDatasets).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText(/model name/i), {
      target: { value: "My Model" },
    });
    fireEvent.click(screen.getByLabelText("Include Customers"));
    fireEvent.click(screen.getByLabelText("Include Orders"));
    fireEvent.click(screen.getByRole("button", { name: /create model/i }));

    await waitFor(() =>
      expect(apiMock.createDataModel).toHaveBeenCalledWith({
        name: "My Model",
        dataset_ids: expect.arrayContaining(["ds-1", "ds-2"]),
      }),
    );
    await waitFor(() => expect(pushMock).toHaveBeenCalledWith("/models/m-1"));
  });

  it("surfaces an API error on failed load", async () => {
    apiMock.listDataModels.mockRejectedValue(new Error("down"));
    render(<DataModelsPage />);
    await waitFor(() =>
      screen.getByText(/couldn't load your data models/i),
    );
  });
});

describe("model detail page — relationships", () => {
  it("renders the graph, relationship list, and analyze section", async () => {
    render(<DataModelDetailPage />);
    await waitFor(() => screen.getByText("Sales Model"));
    expect(screen.getByTestId("model-graph-canvas")).toBeTruthy();
    expect(screen.getByText(/Orders\.customer_id/)).toBeTruthy();
    expect(screen.getByText(/Ask a question about your model/i)).toBeTruthy();
  });

  it("detects and accepts a suggestion (create + accept)", async () => {
    apiMock.detectRelationships.mockResolvedValue({ suggestions: [suggestion] });
    apiMock.createRelationship.mockResolvedValue({ id: "r-new" });
    apiMock.updateRelationship.mockResolvedValue({ id: "r-new" });
    await renderDetail();

    fireEvent.click(screen.getByRole("button", { name: /detect relationships/i }));
    await waitFor(() => screen.getByText(/Suggested relationships/));
    expect(screen.getByText(/Confidence 96%/)).toBeTruthy();
    expect(screen.getByText(/Matching column names/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(() =>
      expect(apiMock.createRelationship).toHaveBeenCalledWith("m-1", {
        source_dataset_id: "ds-2",
        source_column_name: "customer_id",
        target_dataset_id: "ds-1",
        target_column_name: "customer_id",
        relationship_type: "many_to_one",
        join_type: "left",
      }),
    );
    await waitFor(() =>
      expect(apiMock.updateRelationship).toHaveBeenCalledWith("m-1", "r-new", {
        status: "accepted",
      }),
    );
  });

  it("rejects a suggestion without creating anything", async () => {
    apiMock.detectRelationships.mockResolvedValue({ suggestions: [suggestion] });
    await renderDetail();
    fireEvent.click(screen.getByRole("button", { name: /detect relationships/i }));
    await waitFor(() => screen.getByRole("button", { name: "Reject" }));
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(apiMock.createRelationship).not.toHaveBeenCalled());
  });

  it("builds a manual relationship from two tables and columns", async () => {
    apiMock.createRelationship.mockResolvedValue({ id: "r-manual" });
    apiMock.updateRelationship.mockResolvedValue({ id: "r-manual" });
    await renderDetail();

    fireEvent.click(screen.getByRole("button", { name: /add relationship/i }));
    fireEvent.change(screen.getByLabelText("From table"), { target: { value: "ds-2" } });
    fireEvent.change(screen.getByLabelText("From column"), { target: { value: "customer_id" } });
    fireEvent.change(screen.getByLabelText("To table"), { target: { value: "ds-1" } });
    fireEvent.change(screen.getByLabelText("To column"), { target: { value: "customer_id" } });
    fireEvent.click(screen.getByRole("button", { name: /create relationship/i }));

    await waitFor(() =>
      expect(apiMock.createRelationship).toHaveBeenCalledWith("m-1", {
        source_dataset_id: "ds-2",
        source_column_name: "customer_id",
        target_dataset_id: "ds-1",
        target_column_name: "customer_id",
        join_type: "left",
      }),
    );
  });

  it("shows an INCOMPATIBLE_COLUMNS server rejection as an error", async () => {
    apiMock.createRelationship.mockRejectedValue(
      new FakeApiError(422, "INCOMPATIBLE_COLUMNS", "Columns have incompatible types."),
    );
    await renderDetail();
    fireEvent.click(screen.getByRole("button", { name: /add relationship/i }));
    fireEvent.change(screen.getByLabelText("From table"), { target: { value: "ds-2" } });
    fireEvent.change(screen.getByLabelText("From column"), { target: { value: "customer_id" } });
    fireEvent.change(screen.getByLabelText("To table"), { target: { value: "ds-1" } });
    fireEvent.change(screen.getByLabelText("To column"), { target: { value: "customer_id" } });
    fireEvent.click(screen.getByRole("button", { name: /create relationship/i }));
    await waitFor(() =>
      screen.getByText(/rejected by the server|incompatible/i),
    );
  });
});

describe("model detail page — analysis & derived", () => {
  it("asks a cross-table question and renders the verified result", async () => {
    await renderDetail();
    apiMock.analyzeModel.mockResolvedValue({
      analysis_id: "a-9",
      status: "completed",
      question: "Revenue by region?",
      analysis_type: "aggregation",
      confidence: 0.9,
      plan: null,
      sql: { query: "SELECT …", validated: true },
      result: {
        columns: [
          { name: "region", type: "string" },
          { name: "revenue", type: "numeric" },
        ],
        rows: [
          { region: "North", revenue: "480" },
          { region: "South", revenue: "100" },
        ],
        row_count: 2,
        truncated: false,
      },
      summary: "North has the highest reported revenue at 480.",
      visualization: null,
      insights: null,
      evidence: { validated_sql: true, executed: true },
      metadata: null,
      clarification_question: null,
      error: null,
    });
    fireEvent.change(screen.getByPlaceholderText(/revenue by customer region/i), {
      target: { value: "Revenue by region?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => screen.getByText(/North has the highest reported revenue/));
    expect(apiMock.analyzeModel).toHaveBeenCalledWith("m-1", "Revenue by region?");
  });

  it("renders the ambiguous join path clarification", async () => {
    await renderDetail();
    apiMock.analyzeModel.mockRejectedValue(
      new FakeApiError(422, "AMBIGUOUS_JOIN_PATH", "ambiguous", {
        options: [["orders.customer_id -> customers.customer_id"]],
      }),
    );
    fireEvent.change(screen.getByPlaceholderText(/revenue by customer region/i), {
      target: { value: "Q" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() =>
      screen.getByText(/multiple ways to connect these tables/i),
    );
    expect(screen.getByText(/orders\.customer_id -> customers\.customer_id/)).toBeTruthy();
  });

  it("previews and creates a derived dataset, then navigates to it", async () => {
    apiMock.previewDerivedDataset.mockResolvedValue({
      data_model_id: "m-1",
      join_plan: ["orders.customer_id = customers.customer_id"],
      warnings: ["This join can produce duplicated rows…"],
      columns: ["customer_id", "region", "revenue"],
      rows: [["1", "North", "100"]],
      row_count: 1,
    });
    apiMock.createDerivedDataset.mockResolvedValue({
      dataset: { id: "new-ds", name: "Customer Sales", table_name: "souly_derived_x" },
      lineage: { kind: "join_materialization" },
    });
    await renderDetail();

    fireEvent.click(screen.getByRole("button", { name: /create derived dataset/i }));
    fireEvent.change(screen.getByLabelText(/derived dataset name/i), {
      target: { value: "Customer Sales" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    await waitFor(() => screen.getByText(/Join plan:/));
    expect(screen.getByText(/This join can produce duplicated rows/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /save as dataset/i }));
    await waitFor(() => expect(apiMock.createDerivedDataset).toHaveBeenCalled());
    await waitFor(() => expect(pushMock).toHaveBeenCalledWith("/datasets/new-ds"));
  });
});

describe("model graph component", () => {
  it("renders nodes and cardinality labels", () => {
    render(<ModelGraph graph={graph} />);
    expect(screen.getByTestId(`graph-node-souly_dataset_c`)).toBeTruthy();
    expect(screen.getByTestId(`graph-node-souly_dataset_o`)).toBeTruthy();
    expect(screen.getByText("N : 1")).toBeTruthy();
  });
});
