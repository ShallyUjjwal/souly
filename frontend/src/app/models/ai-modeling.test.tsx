import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";

/**
 * Phase 23 frontend tests: AI modeling suggestions on the model detail page —
 * unavailable state (AI_NOT_CONFIGURED), suggestion loading/display,
 * accept/reject/edit, apply with confirmation, and error states.
 */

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
  getDataModel: vi.fn(),
  getDataModelGraph: vi.fn(),
  suggestModel: vi.fn(),
  listModelSuggestions: vi.fn(),
  acceptModelSuggestion: vi.fn(),
  rejectModelSuggestion: vi.fn(),
  editModelSuggestion: vi.fn(),
  applyModel: vi.fn(),
  detectRelationships: vi.fn(),
  createRelationship: vi.fn(),
  updateRelationship: vi.fn(),
  deleteRelationship: vi.fn(),
  analyzeModel: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
  useParams: () => ({ modelId: "m-1" }),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  ApiError: FakeApiError,
}));

import DataModelDetailPage from "@/app/models/[modelId]/page";
import type { DataModelDetail, DataModelGraph, ModelSuggestionEntry } from "@/lib/types";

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
      { column_name: "order_date", detected_type: "date", nullable: false, unique_count: 6, null_count: 0 },
    ],
  },
];

const detail: DataModelDetail = {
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
  relationships: [],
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
  relationships: [],
};

const relSuggestion: ModelSuggestionEntry = {
  id: "s-1",
  data_model_id: "m-1",
  suggestion_type: "relationship",
  payload: {
    source_dataset_id: "ds-2",
    source_table: "Orders",
    source_column: "customer_id",
    target_dataset_id: "ds-1",
    target_table: "Customers",
    target_column: "customer_id",
    cardinality: "many_to_one",
    evidence: ["Compatible data types (integer / integer)", "Value overlap: 100%"],
    band: "high",
  },
  confidence: 0.96,
  validation_score: 0.95,
  status: "pending",
  explanation: "customer ids match",
  batch_id: "b-1",
  reviewed_by: null,
  reviewed_at: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const measureSuggestion: ModelSuggestionEntry = {
  id: "s-2",
  data_model_id: "m-1",
  suggestion_type: "measure",
  payload: {
    name: "Total Revenue",
    expression: "SUM(Orders.revenue)",
    dataset_id: "ds-2",
    table_name: "Orders",
    referenced_columns: [{ dataset_id: "ds-2", column_name: "revenue" }],
  },
  confidence: 0.9,
  validation_score: 0.85,
  status: "pending",
  explanation: "References verified model columns.",
  batch_id: "b-1",
  reviewed_by: null,
  reviewed_at: null,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function runResponse(...entries: ModelSuggestionEntry[]) {
  return { batch_id: "b-1", created: entries.length, expired: 0, suggestions: entries };
}

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.getDataModel.mockResolvedValue(detail);
  apiMock.getDataModelGraph.mockResolvedValue(graph);
});

async function renderDetail() {
  render(<DataModelDetailPage />);
  await waitFor(() => screen.getByText("Sales Model"));
}

describe("AI modeling (Phase 23)", () => {
  it("shows the graceful unavailable state on AI_NOT_CONFIGURED", async () => {
    apiMock.suggestModel.mockRejectedValue(new FakeApiError(503, "AI_NOT_CONFIGURED", "unavailable"));
    await renderDetail();
    fireEvent.click(screen.getByRole("button", { name: /suggest model with ai/i }));
    await waitFor(() =>
      expect(screen.getByText(/AI modeling suggestions are unavailable/i)).toBeInTheDocument(),
    );
    expect(screen.getByText(/You can still build the model manually/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /detect relationships/i })).toBeEnabled();
  });

  it("loads and displays suggestions with backend confidence", async () => {
    apiMock.suggestModel.mockResolvedValue(runResponse(relSuggestion, measureSuggestion));
    await renderDetail();
    fireEvent.click(screen.getByRole("button", { name: /suggest model with ai/i }));
    await waitFor(() => expect(screen.getByText("AI suggestions")).toBeInTheDocument());
    expect(screen.getByText(/Orders\s*\.?\s*customer_id/i)).not.toBeNull();
    expect(screen.getByText(/Total Revenue/)).toBeInTheDocument();
    expect(screen.getByText("SUM(Orders.revenue)")).toBeInTheDocument();
    expect(screen.getAllByText(/High confidence · 95%/i).length).toBeGreaterThan(0);
  });

  it("accepts a suggestion via the API", async () => {
    apiMock.suggestModel.mockResolvedValue(runResponse(relSuggestion));
    apiMock.acceptModelSuggestion.mockResolvedValue({ ...relSuggestion, status: "accepted" });
    await renderDetail();
    fireEvent.click(screen.getByRole("button", { name: /suggest model with ai/i }));
    await waitFor(() => screen.getByText("AI suggestions"));
    fireEvent.click(screen.getByRole("button", { name: /^Accept$/ }));
    await waitFor(() => expect(apiMock.acceptModelSuggestion).toHaveBeenCalledWith("m-1", "s-1"));
    await waitFor(() => expect(screen.getByRole("button", { name: /apply model/i })).toBeInTheDocument());
  });

  it("rejects a suggestion and never offers Apply without acceptances", async () => {
    apiMock.suggestModel.mockResolvedValue(runResponse(relSuggestion));
    apiMock.rejectModelSuggestion.mockResolvedValue({ ...relSuggestion, status: "rejected" });
    await renderDetail();
    fireEvent.click(screen.getByRole("button", { name: /suggest model with ai/i }));
    await waitFor(() => screen.getByText("AI suggestions"));
    fireEvent.click(screen.getByRole("button", { name: /^Reject$/ }));
    await waitFor(() => expect(apiMock.rejectModelSuggestion).toHaveBeenCalledWith("m-1", "s-1"));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: /apply model/i })).not.toBeInTheDocument(),
    );
  });

  it("edits a measure name before accepting", async () => {
    apiMock.suggestModel.mockResolvedValue(runResponse(measureSuggestion));
    apiMock.editModelSuggestion.mockResolvedValue({
      ...measureSuggestion,
      status: "modified",
      payload: { ...measureSuggestion.payload, name: "Revenue" },
    });
    await renderDetail();
    fireEvent.click(screen.getByRole("button", { name: /suggest model with ai/i }));
    await waitFor(() => screen.getByText("AI suggestions"));
    fireEvent.click(screen.getByRole("button", { name: /edit suggestion/i }));
    const input = screen.getByLabelText("Edited definition");
    fireEvent.change(input, { target: { value: "Revenue" } });
    fireEvent.click(screen.getByRole("button", { name: /^Save$/ }));
    await waitFor(() =>
      expect(apiMock.editModelSuggestion).toHaveBeenCalledWith("m-1", "s-2", {
        ...measureSuggestion.payload,
        name: "Revenue",
      }),
    );
  });

  it("applies accepted suggestions after confirmation", async () => {
    const accepted = { ...relSuggestion, status: "accepted" as const };
    apiMock.suggestModel.mockResolvedValue(runResponse(accepted));
    apiMock.applyModel.mockResolvedValue({
      applied_relationships: 1,
      applied_table_roles: 0,
      applied_measures: 0,
      applied_dimensions: 0,
      applied_semantic_types: 0,
      skipped: [],
      warnings: [],
    });
    await renderDetail();
    fireEvent.click(screen.getByRole("button", { name: /suggest model with ai/i }));
    await waitFor(() => screen.getByText("AI suggestions"));
    fireEvent.click(screen.getByRole("button", { name: /apply model/i }));
    expect(screen.getByRole("dialog", { name: /confirm apply/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Apply model$/i }));
    await waitFor(() => expect(apiMock.applyModel).toHaveBeenCalledWith("m-1"));
    await waitFor(() =>
      expect(screen.getByText(/Applied: 1 relationships/i)).toBeInTheDocument(),
    );
  });

  it("surfaces error states from the suggest call", async () => {
    apiMock.suggestModel.mockRejectedValue(new FakeApiError(502, "AI_INVALID_RESPONSE", "bad AI reply"));
    await renderDetail();
    fireEvent.click(screen.getByRole("button", { name: /suggest model with ai/i }));
    await waitFor(() => expect(screen.getByText(/bad AI reply/i)).toBeInTheDocument());
  });

  it("keeps the manual workflow intact alongside AI suggestions", async () => {
    apiMock.suggestModel.mockResolvedValue(runResponse(relSuggestion));
    await renderDetail();
    expect(screen.getByRole("button", { name: /detect relationships/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /add relationship/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /suggest model with ai/i }));
    await waitFor(() => screen.getByText("AI suggestions"));
    expect(screen.getByRole("button", { name: /detect relationships/i })).toBeEnabled();
  });
});
