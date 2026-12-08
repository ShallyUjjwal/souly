import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

const pushMock = vi.fn();
const apiMock = vi.hoisted(() => ({
  listDatasets: vi.fn(),
  listReports: vi.fn(),
  listDashboards: vi.fn(),
  listRecentAnalyses: vi.fn(),
  getAnalysis: vi.fn(),
  getMe: vi.fn(),
  queryAnalysis: vi.fn(),
  uploadDataset: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, refresh: vi.fn(), replace: vi.fn() }),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  getCachedAnalysis: vi.fn(() => undefined),
  ApiError: class ApiError extends Error {
    status = 500;
    code = "INTERNAL_SERVER_ERROR";
    friendlyMessage = "Something went wrong.";
  },
}));

import WorkspacePage from "@/app/page";

function dataset() {
  return {
    id: "ds-1",
    name: "Orders",
    original_filename: "orders.csv",
    source_type: "csv",
    row_count: 1200,
    column_count: 8,
    status: "ready" as const,
    executive_summary: null,
    conclusion: null,
    kpi_source_analysis_ids: [],
    kpi_verified_value_count: 0,
    report_check: null,
    created_at: "2020-01-02T10:00:00",
    updated_at: "2020-01-02T10:00:00",
  };
}

function report() {
  return {
    id: "report-1",
    name: "Q3 review",
    description: null,
    status: "draft",
    source_label: "Orders",
    dataset_id: "ds-1",
    data_model_id: null,
    section_count: 1,
    block_count: 2,
    analysis_count: 1,
    created_at: "2020-01-03T10:00:00",
    updated_at: "2020-01-03T10:00:00",
  };
}

function analysisDetail() {
  return {
    analysis_id: "an-1",
    status: "completed" as const,
    question: "What is total revenue?",
    analysis_type: "kpi" as const,
    sql: { query: "SELECT 1", validated: true },
    result: null,
    visualization: null,
    insights: null,
    summary: "Revenue is 450.",
    dataset_id: "ds-1",
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.listDatasets.mockResolvedValue([dataset()]);
  apiMock.listReports.mockResolvedValue([report()]);
  apiMock.listDashboards.mockResolvedValue([]);
  apiMock.listRecentAnalyses.mockResolvedValue([
    {
      analysis_id: "an-1",
      question: "What is total revenue?",
      created_at: "2020-01-04T10:00:00",
    },
  ]);
  apiMock.getAnalysis.mockResolvedValue(analysisDetail());
  apiMock.getMe.mockResolvedValue({
    authenticated: true,
    id: "user-1",
    email: "ada@example.com",
    display_name: "Ada Lovelace",
    current_workspace_id: "ws-1",
    role: "owner",
    workspaces: [
      {
        id: "ws-1",
        name: "Acme",
        slug: "acme",
        role: "owner" as const,
        created_at: "2020-01-01T10:00:00",
      },
    ],
  });
});

describe("Home dashboard", () => {
  it("uses real workspace records for the greeting, metrics and recent lists", async () => {
    render(<WorkspacePage />);

    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading).toHaveTextContent("Ada");

    expect(screen.getByText("1 ready to analyze")).toBeInTheDocument();
    expect(screen.getAllByText("Q3 review").length).toBeGreaterThan(0);
    expect(screen.getAllByText("What is total revenue?").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Orders").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Acme").length).toBeGreaterThan(0);
    expect(apiMock.getAnalysis).toHaveBeenCalledWith("an-1");
  });

  it("explains the next step when the workspace is empty", async () => {
    apiMock.listDatasets.mockResolvedValue([]);
    apiMock.listReports.mockResolvedValue([]);
    apiMock.listDashboards.mockResolvedValue([]);
    apiMock.listRecentAnalyses.mockResolvedValue([]);
    apiMock.getMe.mockResolvedValue({
      authenticated: false,
      workspaces: [],
    });

    render(<WorkspacePage />);

    await screen.findByRole("heading", { level: 1 });
    expect(screen.getByText("No datasets yet")).toBeInTheDocument();
    expect(screen.getByText("No analyses yet")).toBeInTheDocument();
    expect(screen.getByText("No reports yet")).toBeInTheDocument();
    expect(screen.getByText("No activity in this window")).toBeInTheDocument();
    expect(
      screen.getByText("Upload a dataset to ask your first question"),
    ).toBeInTheDocument();
  });
});
