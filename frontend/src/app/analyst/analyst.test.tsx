import { beforeEach, describe, expect, it, vi } from "vitest";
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
  listInvestigations: vi.fn(),
  createInvestigation: vi.fn(),
  getInvestigation: vi.fn(),
  generateInvestigationPlan: vi.fn(),
  approveInvestigation: vi.fn(),
  runInvestigation: vi.fn(),
  pauseInvestigation: vi.fn(),
  resumeInvestigation: vi.fn(),
  cancelInvestigation: vi.fn(),
  followUpInvestigation: vi.fn(),
  createReportFromInvestigation: vi.fn(),
  createDashboardFromInvestigation: vi.fn(),
  listDatasets: vi.fn(),
  listDataModels: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, assign: vi.fn() }),
  useParams: () => ({ investigationId: "inv-1" }),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  ApiError: FakeApiError,
}));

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

import AnalystPage from "@/app/analyst/page";
import InvestigationWorkspacePage from "@/app/analyst/[investigationId]/page";
import type {
  AnalystInvestigationDetail,
  AnalystInvestigationSummary,
  AnalystStepDetail,
} from "@/lib/types";

const summary: AnalystInvestigationSummary = {
  id: "inv-1",
  title: "Q3 Revenue Investigation",
  goal: "Analyze why revenue declined in September.",
  status: "completed",
  source_label: "Regional Sales",
  dataset_id: "ds-1",
  data_model_id: null,
  step_count: 2,
  completed_steps: 2,
  finding_count: 2,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const step = (over: Partial<AnalystStepDetail>): AnalystStepDetail => ({
  id: over.id ?? "st-1",
  investigation_id: "inv-1",
  step_type: "segmentation",
  title: "Revenue by Region",
  objective: "Compare revenue across regions",
  question: "What is revenue by region?",
  analysis_id: "an-1",
  depends_on: [],
  position: 0,
  status: "completed",
  result_summary: "North leads regional revenue with 700.",
  error: null,
  origin: "plan",
  completed_at: "2026-01-01T00:00:00Z",
  created_at: "2026-01-01T00:00:00Z",
  analysis: {
    analysis_id: "an-1",
    status: "completed",
    question: "What is revenue by region?",
    analysis_type: "aggregation",
    result: {
      columns: [
        { name: "Region", type: "string" },
        { name: "Revenue", type: "numeric" },
      ],
      rows: [
        { Region: "North", Revenue: 700 },
        { Region: "South", Revenue: 180 },
      ],
      row_count: 2,
      truncated: false,
    },
    visualization: {
      primary: { type: "bar", title: "Revenue by Region", description: "d", reason: "r" },
    },
    insights: { summary: "North leads.", generated: true, insights: [] },
    summary: "North leads regional revenue with 700.",
  },
  ...over,
});

const detail: AnalystInvestigationDetail = {
  id: "inv-1",
  title: "Q3 Revenue Investigation",
  goal: "Analyze why revenue declined in September.",
  status: "completed",
  source_label: "Regional Sales",
  dataset_id: "ds-1",
  data_model_id: null,
  max_steps: 12,
  steps: [
    step({}),
    step({
      id: "st-2",
      position: 1,
      title: "Product Performance",
      step_type: "segmentation",
      question: "What is revenue by product?",
      analysis_id: null,
      status: "failed",
      error: "The query could not be executed.",
      result_summary: null,
      analysis: null,
    }),
  ],
  findings: [
    {
      id: "finding_1",
      title: "Revenue by Region",
      statement: "North has the top revenue (700).",
      status: "verified",
      source_analysis_ids: ["an-1"],
      evidence: [{ metric: "North Revenue", value: "700" }],
      step_id: "step_1",
    },
    {
      id: "finding_2",
      title: "Product Performance",
      statement: "Something may be off with products.",
      status: "inconclusive",
      source_analysis_ids: [],
      evidence: [],
      step_id: "step_2",
    },
  ],
  summary: "North leads regional revenue. The product question failed.",
  limitations: ["Findings describe observed results of verified analyses."],
  stop_reason: null,
  adaptive_steps_used: 1,
  runtime_seconds: 4.2,
  budget_exhausted: false,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
  completed_at: "2026-01-01T00:00:00Z",
};

const draftDetail: AnalystInvestigationDetail = {
  ...detail,
  status: "draft",
  steps: [],
  findings: [],
  summary: null,
  adaptive_steps_used: 0,
  runtime_seconds: null,
  completed_at: null,
};

const awaitingDetail: AnalystInvestigationDetail = {
  ...detail,
  status: "awaiting_approval",
  steps: [step({ status: "pending", analysis: null, result_summary: null, analysis_id: null })],
  findings: [],
  summary: null,
  adaptive_steps_used: 0,
  runtime_seconds: null,
  completed_at: null,
};

beforeEach(() => {
  vi.clearAllMocks();
});

describe("AI Analyst entry (/analyst)", () => {
  it("lists investigations with status and progress", async () => {
    apiMock.listInvestigations.mockResolvedValue([summary]);
    render(<AnalystPage />);
    expect(await screen.findByText("Q3 Revenue Investigation")).toBeDefined();
    expect(screen.getByText("completed")).toBeDefined();
    expect(screen.getByText(/2\/2 steps completed/)).toBeDefined();
    expect(screen.getByText(/2 findings/)).toBeDefined();
  });

  it("shows the empty state", async () => {
    apiMock.listInvestigations.mockResolvedValue([]);
    render(<AnalystPage />);
    expect(
      await screen.findByText("No investigations yet"),
    ).toBeDefined();
  });

  it("shows an error state when loading fails", async () => {
    apiMock.listInvestigations.mockRejectedValue(new Error("network"));
    render(<AnalystPage />);
    expect(
      await screen.findByText("We couldn't load your investigations. Please try again."),
    ).toBeDefined();
  });

  it("creates an investigation and routes to the workspace", async () => {
    apiMock.listInvestigations.mockResolvedValue([]);
    apiMock.listDatasets.mockResolvedValue([
      { id: "ds-1", name: "Regional Sales", status: "ready" },
    ]);
    apiMock.listDataModels.mockResolvedValue([]);
    apiMock.createInvestigation.mockResolvedValue({ ...summary, id: "inv-9", status: "draft" });
    render(<AnalystPage />);
    fireEvent.click(await screen.findByRole("button", { name: /new investigation/i }));
    fireEvent.change(await screen.findByLabelText(/what should i investigate/i), {
      target: { value: "Analyze Q3 sales performance." },
    });
    fireEvent.click(screen.getByRole("button", { name: /create investigation/i }));
    await waitFor(() =>
      expect(apiMock.createInvestigation).toHaveBeenCalledWith(
        expect.objectContaining({ goal: "Analyze Q3 sales performance.", dataset_id: "ds-1" }),
      ),
    );
    await waitFor(() => expect(pushMock).toHaveBeenCalledWith("/analyst/inv-9"));
  });
});

describe("Investigation workspace (/analyst/[investigationId])", () => {
  it("offers plan creation on a draft and shows the AI-unavailable degradation", async () => {
    apiMock.getInvestigation.mockResolvedValue(draftDetail);
    apiMock.generateInvestigationPlan.mockRejectedValue(
      new FakeApiError(503, "AI_NOT_CONFIGURED", "Souly's AI engine isn't configured…"),
    );
    render(<InvestigationWorkspacePage />);
    fireEvent.click(await screen.findByRole("button", { name: /create plan/i }));
    expect(
      await screen.findByText("Souly's AI engine isn't configured…"),
    ).toBeDefined();
    expect(apiMock.generateInvestigationPlan).toHaveBeenCalledWith("inv-1");
  });

  it("displays the plan preview with estimated analyses and runs after approval", async () => {
    apiMock.getInvestigation.mockResolvedValue(awaitingDetail);
    apiMock.approveInvestigation.mockResolvedValue({ ...summary, status: "awaiting_approval" });
    apiMock.runInvestigation.mockResolvedValue(detail);
    render(<InvestigationWorkspacePage />);
    expect(await screen.findByText("Souly wants to investigate")).toBeDefined();
    expect(screen.getByText("Estimated analyses: 1")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: /run investigation/i }));
    await waitFor(() => expect(apiMock.runInvestigation).toHaveBeenCalledWith("inv-1"));
    await waitFor(() =>
      expect(screen.getAllByText("Revenue by Region").length).toBeGreaterThan(0),
    );
  });

  it("renders step progress, failures, findings with evidence, and the summary", async () => {
    apiMock.getInvestigation.mockResolvedValue(detail);
    render(<InvestigationWorkspacePage />);
    expect((await screen.findAllByText("Revenue by Region")).length).toBeGreaterThan(0);
    expect((await screen.findAllByText("Product Performance")).length).toBeGreaterThan(0);
    expect(screen.getByText("The query could not be executed.")).toBeDefined();
    expect(screen.getByText("Verified")).toBeDefined();
    expect(screen.getByText("Inconclusive")).toBeDefined();
    expect(screen.getByText("North Revenue: 700")).toBeDefined();
    expect(
      screen.getByText("North has the top revenue (700)."),
    ).toBeDefined();
    expect(screen.getByText(/North leads regional revenue\./)).toBeDefined();
    expect(screen.getByText(/Note: Findings describe observed results/)).toBeDefined();
  });

  it("expands a completed step to show the verified chart and analysis link", async () => {
    apiMock.getInvestigation.mockResolvedValue(detail);
    render(<InvestigationWorkspacePage />);
    const buttons = await screen.findAllByRole("button", { name: /view analysis/i });
    fireEvent.click(buttons[0]);
    expect(await screen.findByTestId("responsive-container")).toBeDefined();
    expect(screen.getByText("Open full analysis")).toBeDefined();
  });

  it("sends a follow-up question as one more bounded step", async () => {
    apiMock.getInvestigation.mockResolvedValue(detail);
    apiMock.followUpInvestigation.mockResolvedValue(detail);
    render(<InvestigationWorkspacePage />);
    fireEvent.change(await screen.findByLabelText(/follow-up question/i), {
      target: { value: "What about by product category?" },
    });
    fireEvent.click(screen.getByRole("button", { name: /ask/i }));
    await waitFor(() =>
      expect(apiMock.followUpInvestigation).toHaveBeenCalledWith(
        "inv-1",
        "What about by product category?",
      ),
    );
  });

  it("creates a report and a dashboard from the completed steps", async () => {
    apiMock.getInvestigation.mockResolvedValue(detail);
    apiMock.createReportFromInvestigation.mockResolvedValue({
      report_id: "r-9",
      sections: 1,
      blocks: 2,
    });
    apiMock.createDashboardFromInvestigation.mockResolvedValue({
      dashboard_id: "d-9",
      items: 2,
    });
    render(<InvestigationWorkspacePage />);
    fireEvent.click(await screen.findByRole("button", { name: /create report/i }));
    await waitFor(() => expect(pushMock).toHaveBeenCalledWith("/reports/r-9"));
    fireEvent.click(screen.getByRole("button", { name: /create dashboard/i }));
    await waitFor(() => expect(pushMock).toHaveBeenCalledWith("/dashboard/d-9"));
  });

  it("shows a friendly error when the AI rejects the plan shape", async () => {
    apiMock.getInvestigation.mockResolvedValue(draftDetail);
    apiMock.generateInvestigationPlan.mockRejectedValue(
      new FakeApiError(502, "AI_INVALID_RESPONSE", "The AI returned something unexpected."),
    );
    render(<InvestigationWorkspacePage />);
    fireEvent.click(await screen.findByRole("button", { name: /create plan/i }));
    expect(
      await screen.findByText("The AI returned something unexpected."),
    ).toBeDefined();
  });
});
