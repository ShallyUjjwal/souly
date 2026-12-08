import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

const pushMock = vi.fn();

const { apiMock, MockApiError } = vi.hoisted(() => {
  class MockApiError extends Error {
    status: number;
    code: string;
    friendlyMessage: string;

    constructor(status: number, code: string, message: string, friendlyMessage: string) {
      super(message);
      this.status = status;
      this.code = code;
      this.friendlyMessage = friendlyMessage;
    }
  }
  return {
    apiMock: {
      listDatasets: vi.fn(),
      uploadDataset: vi.fn(),
      inspectDatasetWorkbook: vi.fn(),
      uploadWorkbook: vi.fn(),
    },
    MockApiError,
  };
});

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, refresh: vi.fn(), replace: vi.fn() }),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  ApiError: MockApiError,
}));

import DatasetsPage from "@/app/datasets/page";

function dataset() {
  return {
    id: "ds-1",
    name: "Monthly Revenue",
    original_filename: "monthly-revenue.csv",
    source_type: "csv",
    row_count: 16,
    column_count: 4,
    status: "ready" as const,
    created_at: "2026-11-11T12:16:14Z",
    updated_at: "2026-11-11T12:16:14Z",
  };
}

beforeEach(() => {
  apiMock.listDatasets.mockReset();
  apiMock.uploadDataset.mockReset();
  apiMock.inspectDatasetWorkbook.mockReset();
  apiMock.uploadWorkbook.mockReset();
});

describe("Datasets page", () => {
  it("renders the datasets returned by the API", async () => {
    apiMock.listDatasets.mockResolvedValue([dataset()]);
    render(<DatasetsPage />);

    // Rendered twice: the desktop table and the small-screen cards.
    expect(await screen.findAllByText("Monthly Revenue")).toHaveLength(2);
    expect(screen.getAllByText("monthly-revenue.csv")).toHaveLength(2);
    expect(screen.queryByText(/couldn't be loaded/i)).not.toBeInTheDocument();
  });

  it("shows the empty state when the workspace has no datasets", async () => {
    apiMock.listDatasets.mockResolvedValue([]);
    render(<DatasetsPage />);

    expect(await screen.findByText("No datasets yet")).toBeInTheDocument();
  });

  it("surfaces the API error instead of an endless loading state", async () => {
    apiMock.listDatasets.mockRejectedValue(
      new MockApiError(
        0,
        "NETWORK_ERROR",
        "Network request failed.",
        "We couldn't reach the Souly backend. Make sure the API server is running, then try again.",
      ),
    );
    render(<DatasetsPage />);

    expect(
      await screen.findByText(/couldn't reach the Souly backend/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Loading datasets/i)).not.toBeInTheDocument();
  });

  it("tells the user to sign in again when the session expired", async () => {
    apiMock.listDatasets.mockRejectedValue(
      new MockApiError(401, "UNAUTHORIZED", "A valid sign-in is required.", "Sign in again."),
    );
    render(<DatasetsPage />);

    expect(
      await screen.findByText(/session expired\. Sign in again/i),
    ).toBeInTheDocument();
  });

  it("refetches the list once a workbook import completes", async () => {
    apiMock.listDatasets.mockResolvedValue([]);
    apiMock.inspectDatasetWorkbook.mockResolvedValue({
      filename: "book.xlsx",
      sheet_count: 2,
      max_sheets: 20,
      sheets: [
        { name: "Sales", row_count: 2, column_count: 2, columns: [] },
        { name: "Returns", row_count: 1, column_count: 2, columns: [] },
      ],
    });
    apiMock.uploadWorkbook.mockResolvedValue({
      filename: "book.xlsx",
      imported_count: 2,
      failed_count: 0,
      datasets: [
        { id: "ds-sales", name: "Book — Sales", row_count: 2, column_count: 2 },
        { id: "ds-returns", name: "Book — Returns", row_count: 1, column_count: 2 },
      ],
      errors: [],
    });
    render(<DatasetsPage />);
    await screen.findByText("No datasets yet");

    const inputs = screen.getAllByLabelText("Upload dataset file");
    fireEvent.change(inputs[0], {
      target: { files: [new File(["x"], "book.xlsx")] },
    });
    await screen.findByText("Choose worksheets");
    fireEvent.click(screen.getByRole("button", { name: "Import 2 worksheets" }));
    await screen.findByText("Import complete");

    expect(apiMock.listDatasets).toHaveBeenCalledTimes(2);
  });

  it("names the worksheet and pluralizes a one-row dataset", async () => {
    apiMock.listDatasets.mockResolvedValue([
      {
        ...dataset(),
        name: "Zz Book — Returns",
        sheet_name: "Returns",
        row_count: 1,
        column_count: 2,
      },
    ]);
    render(<DatasetsPage />);

    // Rendered in both the table and the small-screen card.
    expect(await screen.findAllByText("Worksheet “Returns”")).toHaveLength(2);
    expect(screen.getByText("1 row")).toBeInTheDocument();
    expect(screen.getByText("2 columns")).toBeInTheDocument();
  });
});
