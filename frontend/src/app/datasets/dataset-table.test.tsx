import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const getDatasetGrid = vi.hoisted(() => vi.fn());

vi.mock("@/lib/api", () => ({
  api: { getDatasetGrid },
  ApiError: class ApiError extends Error {
    friendlyMessage = "Something went wrong.";
  },
}));

import { DatasetTable } from "@/components/datasets/dataset-table";

const columns = [
  { name: "region", type: "string" },
  { name: "revenue", type: "integer" },
];

beforeEach(() => {
  getDatasetGrid.mockReset();
  getDatasetGrid.mockResolvedValue({
    dataset_id: "d-1",
    columns: ["region", "revenue"],
    rows: [
      ["North", 400],
      ["South", 200],
    ],
    pagination: { limit: 25, offset: 0, returned: 2, total_rows: 2, has_more: false },
  });
});

describe("Dataset table", () => {
  it("renders server rows and requests a server-side sort when a header is clicked", async () => {
    render(<DatasetTable datasetId="d-1" columns={columns} />);

    expect(await screen.findByText("North")).toBeInTheDocument();
    expect(screen.getByText("South")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /revenue/i }));

    await waitFor(() =>
      expect(getDatasetGrid).toHaveBeenLastCalledWith(
        "d-1",
        expect.objectContaining({ sortBy: "revenue", sortDir: "asc" }),
      ),
    );
  });

  it("hides a column without changing the verified underlying row set", async () => {
    render(<DatasetTable datasetId="d-1" columns={columns} />);

    expect(await screen.findByText("North")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: /region/i }));

    expect(screen.queryByText("North")).not.toBeInTheDocument();
    expect(getDatasetGrid).toHaveBeenCalledTimes(1);
  });
});
