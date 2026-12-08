import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SemanticReview } from "@/components/datasets/semantic-review";
import type { DatasetSemanticsResponse, SemanticColumnState } from "@/lib/types";

const getDatasetSemantics = vi.fn();
const classifyDatasetSemantics = vi.fn();
const saveDatasetSemantics = vi.fn();

vi.mock("@/lib/api", () => {
  class ApiError extends Error {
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
  return {
    api: {
      getDatasetSemantics: (...a: unknown[]) => getDatasetSemantics(...a),
      classifyDatasetSemantics: (...a: unknown[]) => classifyDatasetSemantics(...a),
      saveDatasetSemantics: (...a: unknown[]) => saveDatasetSemantics(...a),
    },
    ApiError,
  };
});

function column(overrides: Partial<SemanticColumnState> & { name: string }): SemanticColumnState {
  return {
    id: `id-${overrides.name}`,
    storage_type: "string",
    detection: {
      semantic_type: "category",
      label: "Category",
      confidence: 0.82,
      reason: "Values repeat across rows.",
      recommended_role: "dimension",
      source: "rules",
      alternatives: [],
    },
    ai: null,
    override_semantic_type: null,
    override_role: null,
    effective_semantic_type: "category",
    effective_role: "dimension",
    profile_role: "likely_dimension",
    sensitive: false,
    signals: {},
    warnings: [],
    ...overrides,
  };
}

function response(columns: SemanticColumnState[], extra: Partial<DatasetSemanticsResponse> = {}): DatasetSemanticsResponse {
  return {
    dataset_id: "ds-1",
    columns,
    summary: {
      column_count: columns.length,
      measures: [],
      dimensions: ["region"],
      identifiers: [],
      time_columns: [],
      sensitive_columns: columns.filter((c) => c.sensitive).map((c) => c.name),
      unknown_columns: [],
      average_confidence: 0.8,
      low_confidence_count: 1,
      overridden_count: 0,
    },
    ai_status: "not_run",
    ai_generated_at: null,
    notice: null,
    ...extra,
  };
}

const region = column({ name: "region" });
const contact = column({
  name: "contact",
  sensitive: true,
  detection: {
    semantic_type: "email",
    label: "Email",
    confidence: 0.98,
    reason: "100% of sampled values look like email addresses.",
    recommended_role: "attribute",
    source: "rules",
    alternatives: [],
  },
  effective_semantic_type: "email",
  effective_role: "attribute",
});
const vague = column({
  name: "field_a",
  detection: {
    semantic_type: "text",
    label: "Free text",
    confidence: 0.5,
    reason: "Mostly distinct short strings with no recognisable pattern.",
    recommended_role: "attribute",
    source: "rules",
    alternatives: [],
  },
});

beforeEach(() => {
  getDatasetSemantics.mockReset();
  classifyDatasetSemantics.mockReset();
  saveDatasetSemantics.mockReset();
});

describe("SemanticReview", () => {
  it("shows meaning, confidence, reasons and personal-data and review flags", async () => {
    getDatasetSemantics.mockResolvedValue(response([region, contact, vague]));
    render(<SemanticReview datasetId="ds-1" />);

    expect(await screen.findByText("100% of sampled values look like email addresses.")).toBeInTheDocument();
    const contactRow = screen.getByRole("rowheader", { name: /contact/ }).closest("tr")!;
    expect(within(contactRow).getByText("Personal data")).toBeInTheDocument();
    expect(within(contactRow).getByRole("meter")).toHaveAttribute("aria-valuenow", "98");
    const vagueRow = screen.getByRole("rowheader", { name: /field_a/ }).closest("tr")!;
    expect(within(vagueRow).getByText("Needs review")).toBeInTheDocument();
  });

  it("accepting a detection saves it as the user's override", async () => {
    getDatasetSemantics.mockResolvedValue(response([region]));
    saveDatasetSemantics.mockResolvedValue(
      response([{ ...region, override_semantic_type: "category", override_role: "dimension" }]),
    );
    render(<SemanticReview datasetId="ds-1" />);

    fireEvent.click(await screen.findByRole("button", { name: "Accept detected meaning for region" }));
    fireEvent.click(screen.getByRole("button", { name: /Save 1 change/ }));

    await waitFor(() =>
      expect(saveDatasetSemantics).toHaveBeenCalledWith("ds-1", [
        { column_id: "id-region", semantic_type: "category", role: "dimension" },
      ]),
    );
    expect(await screen.findByText(/now use your column roles/)).toBeInTheDocument();
  });

  it("manual override uses the selects, and rejected rows show the server's reason", async () => {
    const { ApiError } = await import("@/lib/api");
    getDatasetSemantics.mockResolvedValue(response([contact]));
    saveDatasetSemantics.mockRejectedValue(
      new ApiError(422, "SEMANTIC_OVERRIDE_INVALID", "Nothing was saved.", {
        errors: [{ column_id: "id-contact", message: "Currency amount needs numeric values." }],
      }),
    );
    render(<SemanticReview datasetId="ds-1" />);

    fireEvent.change(await screen.findByLabelText("Meaning of contact"), { target: { value: "currency" } });
    fireEvent.click(screen.getByRole("button", { name: /Save 1 change/ }));

    expect(await screen.findByText("Currency amount needs numeric values.")).toBeInTheDocument();
    expect(screen.getByText("Nothing was saved.")).toBeInTheDocument();
  });

  it("runs AI review and surfaces a degraded notice", async () => {
    getDatasetSemantics.mockResolvedValue(response([region]));
    classifyDatasetSemantics.mockResolvedValue(
      response([region], { ai_status: "unavailable", notice: "AI review is temporarily unavailable." }),
    );
    render(<SemanticReview datasetId="ds-1" />);

    fireEvent.click(await screen.findByRole("button", { name: /Run AI review/ }));
    expect(await screen.findByText("AI review is temporarily unavailable.")).toBeInTheDocument();
  });

  it("read-only mode hides editing controls", async () => {
    getDatasetSemantics.mockResolvedValue(response([region]));
    render(<SemanticReview datasetId="ds-1" canEdit={false} />);
    expect(await screen.findByText("Values repeat across rows.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Run AI review/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Meaning of region")).not.toBeInTheDocument();
  });
});
