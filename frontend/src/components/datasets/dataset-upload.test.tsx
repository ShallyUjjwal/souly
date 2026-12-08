import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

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
      inspectDatasetWorkbook: vi.fn(),
      uploadWorkbook: vi.fn(),
      uploadDataset: vi.fn(),
    },
    MockApiError,
  };
});

vi.mock("@/lib/api", () => ({
  api: apiMock,
  ApiError: MockApiError,
}));

import { UploadDatasetButton } from "@/components/datasets/dataset-components";
import { GUEST_USAGE_CHANGED } from "@/lib/guest-events";

function workbookFile(name = "report.xlsx") {
  return new File(["placeholder"], name, {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  });
}

function inspectResponse() {
  return {
    filename: "report.xlsx",
    sheet_count: 2,
    max_sheets: 20,
    sheets: [
      { name: "Sales", row_count: 1, column_count: 2, columns: ["Product", "Revenue"] },
      { name: "Returns", row_count: 2, column_count: 2, columns: ["Product", "Refund"] },
    ],
  };
}

async function stageWorkbook(onImported?: () => void) {
  render(<UploadDatasetButton onImported={onImported} />);
  fireEvent.change(screen.getByLabelText("Upload dataset file"), {
    target: { files: [workbookFile()] },
  });
  await screen.findByText("Choose worksheets");
}

beforeEach(() => {
  apiMock.inspectDatasetWorkbook.mockReset();
  apiMock.uploadWorkbook.mockReset();
  apiMock.uploadDataset.mockReset();
});

describe("UploadDatasetButton workbook flow", () => {
  it("labels sheet sizes with correct singular and plural wording", async () => {
    apiMock.inspectDatasetWorkbook.mockResolvedValue(inspectResponse());

    await stageWorkbook();

    expect(screen.getByText(/2 worksheets · up to 20 per import/)).toBeInTheDocument();
    expect(screen.getByText("1 row · 2 columns")).toBeInTheDocument();
    expect(screen.getByText("2 rows · 2 columns")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Import 2 worksheets" })).toBeInTheDocument();
  });

  it("shows the singular Import label when one worksheet is selected", async () => {
    apiMock.inspectDatasetWorkbook.mockResolvedValue(inspectResponse());

    await stageWorkbook();
    fireEvent.click(screen.getByRole("checkbox", { name: /Returns/ }));

    expect(screen.getByRole("button", { name: "Import 1 worksheet" })).toBeInTheDocument();
  });

  it("shows full dataset names, not a truncating label, and refreshes the parent", async () => {
    const onImported = vi.fn();
    const usageListener = vi.fn();
    window.addEventListener(GUEST_USAGE_CHANGED, usageListener);
    apiMock.inspectDatasetWorkbook.mockResolvedValue(inspectResponse());
    apiMock.uploadWorkbook.mockResolvedValue({
      filename: "report.xlsx",
      imported_count: 2,
      failed_count: 0,
      datasets: [
        { id: "ds-sales", name: "Zz Verify Book 20261203 — Sales", row_count: 2, column_count: 2 },
        { id: "ds-returns", name: "Zz Verify Book 20261203 — Returns", row_count: 1, column_count: 2 },
      ],
      errors: [],
    });

    await stageWorkbook(onImported);
    fireEvent.click(screen.getByRole("button", { name: "Import 2 worksheets" }));

    const sales = await screen.findByText("Zz Verify Book 20261203 — Sales");
    expect(screen.getByText("Zz Verify Book 20261203 — Returns")).toBeInTheDocument();
    expect(sales.className).toContain("break-words");
    expect(sales.className).not.toContain("truncate");
    expect(screen.getByText(/2 of 2 selected worksheets imported/)).toBeInTheDocument();
    expect(onImported).toHaveBeenCalledTimes(1);
    expect(usageListener).toHaveBeenCalledTimes(1);

    window.removeEventListener(GUEST_USAGE_CHANGED, usageListener);
  });

  it("reports a partial workbook import with the right counts", async () => {
    apiMock.inspectDatasetWorkbook.mockResolvedValue(inspectResponse());
    apiMock.uploadWorkbook.mockResolvedValue({
      filename: "report.xlsx",
      imported_count: 1,
      failed_count: 1,
      datasets: [
        { id: "ds-sales", name: "Zz Verify Book 20261203 — Sales", row_count: 2, column_count: 2 },
      ],
      errors: [{ sheet_name: "Empty", message: "The worksheet has no data rows to import." }],
    });

    await stageWorkbook();
    fireEvent.click(screen.getByRole("button", { name: "Import 2 worksheets" }));

    expect(await screen.findByText(/1 of 2 selected worksheets imported/)).toBeInTheDocument();
    expect(screen.getByText("Not imported")).toBeInTheDocument();
    expect(screen.getByText(/no data rows to import/)).toBeInTheDocument();
  });
});

describe("UploadDatasetButton plain upload", () => {
  it("uploads a non-workbook file and notifies the parent", async () => {
    apiMock.uploadDataset.mockResolvedValue({ id: "ds-1" });
    const onUploaded = vi.fn();
    render(<UploadDatasetButton onUploaded={onUploaded} />);

    fireEvent.change(screen.getByLabelText("Upload dataset file"), {
      target: { files: [workbookFile("plain.csv")] },
    });

    expect(await screen.findByRole("button", { name: "Upload dataset" })).toBeInTheDocument();
    expect(onUploaded).toHaveBeenCalledWith({ id: "ds-1" });
  });
});
