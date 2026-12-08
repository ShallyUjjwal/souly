import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import type { DatasetSchemaResponse, SchemaValidationResponse } from "@/lib/types";

const apiMock = vi.hoisted(() => ({
  getDatasetSchema: vi.fn(),
  validateDatasetSchema: vi.fn(),
  saveDatasetSchema: vi.fn(),
  suggestDatasetSchema: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "ds-1" }),
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn(), replace: vi.fn() }),
}));

vi.mock("next/link", () => ({
  default: ({ href, children, ...props }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  ApiError: class ApiError extends Error {
    status = 500;
    code = "INTERNAL_SERVER_ERROR";
    friendlyMessage = "Something went wrong.";
    constructor(
      public _status?: number,
      public _code?: string,
      message?: string,
      public details?: unknown,
    ) {
      super(message ?? "Something went wrong.");
      this.friendlyMessage = message ?? "Something went wrong.";
    }
  },
}));

import DatasetSchemaPage from "@/app/datasets/[id]/schema/page";

function schema(overrides: Partial<DatasetSchemaResponse> = {}): DatasetSchemaResponse {
  return {
    dataset_id: "ds-1",
    name: "Orders",
    status: "ready",
    schema_status: "detected",
    schema_version: 1,
    processing_stage: "ready",
    processing_progress: 100,
    processing_error: null,
    raw_available: true,
    detected_at: "2026-01-01T00:00:00+00:00",
    ai_generated_at: null,
    columns: [
      {
        id: "c-amount",
        name: "amount",
        original_name: "Amount",
        detected_type: "string",
        ai_type: "decimal",
        final_type: "string",
        nullable: true,
        is_primary_key: false,
        is_unique: false,
        excluded: false,
        confidence: 0.55,
        role: "text",
        null_count: 0,
        null_percentage: 0,
        distinct_count: 3,
        unique_percentage: 100,
        sample_values: ["10", "20", "oops"],
        min_value: null,
        max_value: null,
        date_patterns: [],
        primary_key_candidate: false,
        invalid_count: 1,
        invalid_samples: ["oops"],
        candidates: [],
        issues: ["1 of 3 non-null values look like integer; the column is kept as TEXT."],
      },
      {
        id: "c-order",
        name: "order_id",
        original_name: "order_id",
        detected_type: "integer",
        ai_type: null,
        final_type: "integer",
        nullable: false,
        is_primary_key: false,
        is_unique: false,
        excluded: false,
        confidence: 1,
        role: "likely_identifier",
        null_count: 0,
        null_percentage: 0,
        distinct_count: 3,
        unique_percentage: 100,
        sample_values: [1, 2, 3],
        min_value: 1,
        max_value: 3,
        date_patterns: [],
        primary_key_candidate: true,
        invalid_count: 0,
        invalid_samples: [],
        candidates: [],
        issues: [],
      },
    ],
    ...overrides,
  };
}

function validation(overrides: Partial<SchemaValidationResponse> = {}): SchemaValidationResponse {
  return {
    valid: false,
    can_save: false,
    strategy: "reject",
    columns: [
      {
        name: "amount",
        final_type: "decimal",
        invalid_count: 1,
        invalid_samples: ["oops"],
        null_count: 0,
        nullable_conflict_count: 0,
        duplicate_count: 0,
        issues: ["1 values cannot be converted to decimal."],
      },
      {
        name: "order_id",
        final_type: "integer",
        invalid_count: 0,
        invalid_samples: [],
        null_count: 0,
        nullable_conflict_count: 0,
        duplicate_count: 0,
        issues: [],
      },
    ],
    errors: ["1 values cannot be converted. Correct the types or explicitly choose NULL."],
    warnings: [],
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.getDatasetSchema.mockResolvedValue(schema());
  apiMock.validateDatasetSchema.mockResolvedValue(validation());
  apiMock.suggestDatasetSchema.mockResolvedValue({
    dataset_id: "ds-1",
    columns: schema().columns,
    ai_generated_at: "2026-01-02T00:00:00+00:00",
    notice: "AI suggestions are advisory. Final types are unchanged until you save them.",
  });
  apiMock.saveDatasetSchema.mockResolvedValue(
    schema({ schema_status: "reviewed", schema_version: 2, ai_generated_at: "2026-01-02T00:00:00+00:00" }),
  );
});

describe("Schema review", () => {
  it("shows detected and AI types separately and lets the user accept one", async () => {
    render(<DatasetSchemaPage />);

    expect(await screen.findByRole("heading", { name: "Review every column." })).toBeInTheDocument();
    const amountSelect = screen.getByLabelText("Final type for amount") as HTMLSelectElement;
    expect(amountSelect.value).toBe("string");
    expect(screen.getByText("decimal")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Use" }));
    expect(amountSelect.value).toBe("decimal");
  });

  it("sends the edited schema to validation and renders blocking issues", async () => {
    render(<DatasetSchemaPage />);

    const amountSelect = (await screen.findByLabelText("Final type for amount")) as HTMLSelectElement;
    fireEvent.change(amountSelect, { target: { value: "decimal" } });
    fireEvent.click(screen.getAllByRole("button", { name: /^Validate$/ })[0]);

    await waitFor(() => expect(apiMock.validateDatasetSchema).toHaveBeenCalled());
    const [id, columns, strategy] = apiMock.validateDatasetSchema.mock.calls[0];
    expect(id).toBe("ds-1");
    expect(strategy).toBe("reject");
    expect(columns.find((column: { id: string }) => column.id === "c-amount").final_type).toBe(
      "decimal",
    );
    expect(await screen.findByText(/1 values cannot be converted/)).toBeInTheDocument();
  });

  it("supports primary keys, exclusion and resets all draft edits", async () => {
    render(<DatasetSchemaPage />);

    const orderRow = (await screen.findByLabelText("Column name for order_id")).closest("tr");
    expect(orderRow).not.toBeNull();
    fireEvent.click(within(orderRow as HTMLElement).getByTitle(/Primary key/));

    const amountRow = screen.getByLabelText("Column name for Amount").closest("tr");
    fireEvent.click(within(amountRow as HTMLElement).getByRole("button", { name: "Exclude" }));
    expect(screen.getByText(/1 excluded/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Reset" }));
    expect(screen.getAllByRole("button", { name: "Exclude" })).toHaveLength(2);
    expect(screen.queryByText(/1 excluded/)).not.toBeInTheDocument();
  });

  it("confirms and saves a new schema version", async () => {
    render(<DatasetSchemaPage />);

    await screen.findByLabelText("Final type for amount");
    fireEvent.change(screen.getByLabelText("Final type for amount"), {
      target: { value: "decimal" },
    });
    fireEvent.click(screen.getAllByRole("button", { name: /Save schema/ })[0]);

    const dialog = await screen.findByRole("dialog", { name: "Apply this schema?" });
    expect(within(dialog).getByText(/amount: STRING → DECIMAL/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: /Save version 2/ }));

    await waitFor(() => expect(apiMock.saveDatasetSchema).toHaveBeenCalled());
    const [, columns, strategy, version] = apiMock.saveDatasetSchema.mock.calls[0];
    expect(version).toBe(1);
    expect(strategy).toBe("reject");
    expect(columns.find((column: { id: string }) => column.id === "c-amount").final_type).toBe(
      "decimal",
    );
    expect(await screen.findByText(/Version 2 is now used everywhere/)).toBeInTheDocument();
  });

  it("does not show schema controls while the dataset is still processing", async () => {
    apiMock.getDatasetSchema.mockResolvedValue(
      schema({
        status: "processing",
        schema_status: "processing",
        processing_stage: "profiling",
        processing_progress: 80,
        columns: [],
      }),
    );
    render(<DatasetSchemaPage />);

    expect(await screen.findByText("profiling")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "80");
    expect(screen.queryByLabelText("Final type for amount")).not.toBeInTheDocument();
  });
});
