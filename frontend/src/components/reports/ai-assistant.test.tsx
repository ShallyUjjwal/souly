import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";

/**
 * Phase 24 frontend tests: the AI Report Assistant side panel on the report
 * builder page — opening, suggestion generation/preview, apply/dismiss,
 * executive summary, rewrite, conclusion, report check, missing analysis,
 * evidence/source indicators, stale warning, AI unavailable, and error states.
 */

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
  getReport: vi.fn(),
  updateReport: vi.fn(),
  aiExecutiveSummary: vi.fn(),
  aiConclusion: vi.fn(),
  aiRewriteReport: vi.fn(),
  aiRestructureReport: vi.fn(),
  aiMissingAnalysis: vi.fn(),
  aiCheckReport: vi.fn(),
  aiAnalyzeReport: vi.fn(),
  applyReportAIAction: vi.fn(),
  dismissReportAIAction: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  ApiError: FakeApiError,
}));

import { AIReportAssistant } from "@/components/reports/ai-assistant";
import type { ReportAIActionEntry, ReportDetail } from "@/lib/types";

const report: ReportDetail = {
  id: "r-1",
  name: "Q3 Sales Performance",
  description: null,
  status: "draft",
  source_label: "Regional Sales",
  dataset_id: "ds-1",
  data_model_id: null,
  dataset_name: "Regional Sales",
  source_updated_at: null,
  sections: [{ id: "sec-1", title: "Revenue", description: null, position: 0, created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" }],
  blocks: [
    {
      id: "b-1",
      report_id: "r-1",
      section_id: "sec-1",
      block_type: "chart",
      analysis_id: "a-1",
      title: "Revenue by Region",
      description: null,
      content: null,
      position: 0,
      width: 1,
      configuration: null,
      analysis: null,
      analysis_available: true,
      summary: null,
      summary_source_analysis_id: null,
      key_observation: null,
      evidence: [],
      source_question: null,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    },
  ],
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function textAction(overrides: Partial<ReportAIActionEntry> = {}): ReportAIActionEntry {
  return {
    id: "act-1",
    report_id: "r-1",
    action_type: "executive_summary",
    input_context_hash: "h",
    request_text: null,
    proposed_changes: { text: "North generated 700 in revenue.", source_analysis_ids: ["a-1"] },
    result: {
      text: "North generated 700 in revenue.",
      target: "report.executive_summary",
      claims: [{ text: "North generated 700 in revenue.", status: "verified" }],
      supported: true,
    },
    reason: "Grounded in verified analyses.",
    status: "suggested",
    applied_at: null,
    reviewed_by: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
});

function renderPanel(props: Partial<Parameters<typeof AIReportAssistant>[0]> = {}) {
  const onReportUpdated = vi.fn();
  const onNotify = vi.fn();
  render(
    <AIReportAssistant
      report={report}
      open={true}
      onClose={vi.fn()}
      onReportUpdated={onReportUpdated}
      onNotify={onNotify}
      {...props}
    />,
  );
  return { onReportUpdated, onNotify };
}

describe("AI Report Assistant", () => {
  it("opens with the quick actions and ask box", async () => {
    renderPanel();
    expect(screen.getByRole("complementary", { name: /ai report assistant/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /create executive summary/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /improve report structure/i })).toBeInTheDocument();
    expect(screen.getByLabelText("Ask Souly…")).toBeInTheDocument();
  });

  it("generates an executive summary suggestion with a verified claim badge", async () => {
    apiMock.aiExecutiveSummary.mockResolvedValue(textAction());
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /create executive summary/i }));
    await waitFor(() => expect(screen.getByLabelText("AI suggestion")).toBeInTheDocument());
    expect(screen.getAllByText(/North generated 700 in revenue/).length).toBeGreaterThan(0);
    expect(screen.getByText("verified")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Apply$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /dismiss/i })).toBeInTheDocument();
  });

  it("shows the source indicator with analysis count", async () => {
    apiMock.aiExecutiveSummary.mockResolvedValue(textAction());
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /create executive summary/i }));
    await waitFor(() => screen.getByText(/based on 1 verified analysis/i));
    fireEvent.click(screen.getByText(/based on 1 verified analysis/i));
    expect(screen.getByText(/Revenue by Region/)).toBeInTheDocument();
  });

  it("flags unsupported claims instead of presenting them as verified", async () => {
    apiMock.aiExecutiveSummary.mockResolvedValue(
      textAction({
        result: {
          text: "Customers are becoming more loyal.",
          claims: [{ text: "Customers are becoming more loyal.", status: "unsupported" }],
          supported: false,
        },
      }),
    );
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /create executive summary/i }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
    expect(screen.getByText(/could not verify some statements/i)).toBeInTheDocument();
    expect(screen.getByText("unsupported")).toBeInTheDocument();
  });

  it("does not offer Apply for a suggestion with unsupported claims", async () => {
    apiMock.aiExecutiveSummary.mockResolvedValue(
      textAction({
        result: {
          text: "Revenue reached 12.4M.",
          claims: [{ text: "Revenue reached 12.4M.", status: "unsupported" }],
          supported: false,
        },
      }),
    );
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /create executive summary/i }));
    const apply = await screen.findByRole("button", { name: /^Apply$/i });
    expect(apply).toBeDisabled();
    expect(screen.getByText(/can't be applied/i)).toBeInTheDocument();
    fireEvent.click(apply);
    expect(apiMock.applyReportAIAction).not.toHaveBeenCalled();
    // Dismiss stays available.
    expect(screen.getByRole("button", { name: /dismiss/i })).toBeEnabled();
  });

  it("does not offer Apply for a rewrite that changes numbers", async () => {
    apiMock.aiRewriteReport.mockResolvedValue(
      textAction({
        action_type: "rewrite",
        result: {
          audience: "simple",
          changes: [
            {
              target: "b-2",
              before: "North generated 700 of revenue.",
              after: "North brought in 999.",
              numbers_preserved: false,
              claims: [],
            },
          ],
          all_numbers_preserved: false,
        },
      }),
    );
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /rewrite report text/i }));
    const apply = await screen.findByRole("button", { name: /^Apply$/i });
    expect(apply).toBeDisabled();
    expect(screen.getByText(/changes numbers/i)).toBeInTheDocument();
  });

  it("applies a suggestion and updates the report", async () => {
    apiMock.aiExecutiveSummary.mockResolvedValue(textAction());
    apiMock.applyReportAIAction.mockResolvedValue({
      applied: { block_id: "b-9", replaced: false, variant: "executive_summary" },
      report,
    });
    const { onReportUpdated, onNotify } = renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /create executive summary/i }));
    await waitFor(() => screen.getByRole("button", { name: /^Apply$/i }));
    fireEvent.click(screen.getByRole("button", { name: /^Apply$/i }));
    await waitFor(() => expect(apiMock.applyReportAIAction).toHaveBeenCalledWith("r-1", "act-1"));
    await waitFor(() => expect(onReportUpdated).toHaveBeenCalled());
    await waitFor(() => expect(onNotify).toHaveBeenCalledWith(expect.stringMatching(/applied/i)));
  });

  it("dismisses a suggestion", async () => {
    apiMock.aiExecutiveSummary.mockResolvedValue(textAction());
    apiMock.dismissReportAIAction.mockResolvedValue(textAction({ status: "dismissed" }));
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /create executive summary/i }));
    await waitFor(() => screen.getByRole("button", { name: /dismiss/i }));
    fireEvent.click(screen.getByRole("button", { name: /dismiss/i }));
    await waitFor(() => expect(apiMock.dismissReportAIAction).toHaveBeenCalledWith("r-1", "act-1"));
    await waitFor(() => expect(screen.getByText(/dismissed — kept for reference/i)).toBeInTheDocument());
  });

  it("previews rewrites with before/after and number preservation", async () => {
    apiMock.aiRewriteReport.mockResolvedValue(
      textAction({
        action_type: "rewrite",
        result: {
          audience: "simple",
          changes: [
            {
              target: "b-2",
              before: "North generated 700 of revenue.",
              after: "North brought in 700.",
              numbers_preserved: true,
              claims: [],
            },
          ],
          all_numbers_preserved: true,
        },
      }),
    );
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /rewrite report text/i }));
    await waitFor(() => expect(screen.getByLabelText("Proposed rewrites")).toBeInTheDocument());
    expect(screen.getByText("Before")).toBeInTheDocument();
    expect(screen.getByText("Numbers unchanged")).toBeInTheDocument();
  });

  it("shows restructure preview as an ordered list", async () => {
    apiMock.aiRestructureReport.mockResolvedValue(
      textAction({
        action_type: "restructure",
        result: {
          kind: "restructure",
          order: ["sec-1"],
          renames: { "sec-1": "Revenue Overview" },
          preview: [{ section_id: "sec-1", before_title: "Revenue", after_title: "Revenue Overview", position: 1 }],
        },
      }),
    );
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /improve report structure/i }));
    await waitFor(() => expect(screen.getByLabelText("Proposed structure")).toBeInTheDocument());
    expect(screen.getByText("Revenue Overview")).toBeInTheDocument();
    expect(screen.getByText(/was “Revenue”/)).toBeInTheDocument();
  });

  it("lists report check categories and the stale warning", async () => {
    apiMock.aiCheckReport.mockResolvedValue(
      textAction({
        action_type: "check",
        result: {
          checks: [
            { category: "evidence", status: "complete", detail: "All analytical blocks reference analyses." },
            { category: "structure", status: "attention", detail: "No executive summary." },
          ],
          issues: [{ category: "structure", title: "Executive summary is missing", detail: "Add one." }],
          stale: { stale: true, newest_completed_at: "2026-09-01T00:00:00Z", age_days: 30, message: "Some report content may be outdated. Last verified 2026-09-01." },
          ai_observations: [],
        },
      }),
    );
    renderPanel({ onOpenRefresh: vi.fn() });
    fireEvent.click(screen.getByRole("button", { name: /check report/i }));
    await waitFor(() => expect(screen.getByText(/may be outdated/i)).toBeInTheDocument());
    expect(screen.getByText(/Refresh Report/i)).toBeInTheDocument();
    expect(screen.queryByText(/score/i)).not.toBeInTheDocument();
  });

  it("renders missing-analysis suggestions without claiming results exist", async () => {
    apiMock.aiMissingAnalysis.mockResolvedValue(
      textAction({
        action_type: "missing_analysis",
        result: {
          suggestions: [
            { type: "missing_analysis", title: "Average Order Value", reason: "Revenue and order counts exist." },
          ],
        },
      }),
    );
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /find missing analysis/i }));
    await waitFor(() => expect(screen.getByText(/Average Order Value/)).toBeInTheDocument());
    expect(screen.getByText(/no result exists yet/i)).toBeInTheDocument();
    expect(screen.getByText(/Open the dataset to run this analysis/i)).toBeInTheDocument();
  });

  it("degrades gracefully when AI is not configured", async () => {
    apiMock.aiExecutiveSummary.mockRejectedValue(new FakeApiError(503, "AI_NOT_CONFIGURED", "unavailable"));
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /create executive summary/i }));
    await waitFor(() =>
      expect(screen.getByText(/AI report assistance is unavailable/i)).toBeInTheDocument(),
    );
    expect(screen.getByText(/continue editing the report manually/i)).toBeInTheDocument();
    // Manual workflow untouched: actions are still listed.
    expect(screen.getByRole("button", { name: /create executive summary/i })).toBeEnabled();
  });

  it("surfaces AI failure errors", async () => {
    apiMock.aiExecutiveSummary.mockRejectedValue(new FakeApiError(502, "AI_INVALID_RESPONSE", "bad reply"));
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: /create executive summary/i }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
    expect(screen.getByText(/bad reply/)).toBeInTheDocument();
  });
});
