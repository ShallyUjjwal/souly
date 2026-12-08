import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";

const pushMock = vi.fn();
const getAnalysisMock = vi.fn();
const getCachedAnalysisMock = vi.fn();
const getConversationMock = vi.fn();
const postMessageMock = vi.fn();
const listAnalysisEvaluationsMock = vi.fn();

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "id-1" }),
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("@/lib/api", () => ({
  getCachedAnalysis: (...a: unknown[]) => getCachedAnalysisMock(...a),
  api: {
    getAnalysis: (...a: unknown[]) => getAnalysisMock(...a),
    getConversation: (...a: unknown[]) => getConversationMock(...a),
    postConversationMessage: (...a: unknown[]) => postMessageMock(...a),
    listAnalysisEvaluations: (...a: unknown[]) => listAnalysisEvaluationsMock(...a),
  },
}));

import AnalysisPage from "@/app/analysis/[id]/page";
import ConversationPage from "@/app/conversations/[id]/page";

beforeEach(() => {
  vi.clearAllMocks();
  getCachedAnalysisMock.mockReturnValue(undefined);
  listAnalysisEvaluationsMock.mockResolvedValue({ evaluations: [] });
});

describe("analysis page — clarification state", () => {
  it("renders the backend's clarification question with a re-ask flow", async () => {
    getAnalysisMock.mockResolvedValue({
      analysis_id: "an-1",
      status: "needs_clarification",
      question: "How is revenue doing?",
      analysis_type: "exploratory",
      sql: null,
      result: null,
      visualization: null,
      insights: null,
      summary: null,
      dataset_id: "ds-1",
      clarification_question: "Which metric should I use?",
    });

    render(<AnalysisPage />);

    await waitFor(() =>
      expect(screen.getByText("Which metric should I use?")).toBeInTheDocument(),
    );
    expect(screen.getByLabelText(/clarified question/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run analysis" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
  });
});

function completedAnalysis(overrides: Record<string, unknown> = {}) {
  return {
    analysis_id: "an-1",
    status: "completed",
    question: "What is total revenue?",
    analysis_type: "kpi",
    sql: { query: "SELECT SUM(revenue) AS total_revenue FROM t", validated: true },
    result: {
      columns: [{ name: "total_revenue", type: "numeric" }],
      rows: [{ total_revenue: "450" }],
      row_count: 1,
      truncated: false,
    },
    visualization: null,
    insights: null,
    summary: "Total revenue is 450.",
    dataset_id: "ds-1",
    evidence: {
      source: "dataset",
      dataset_id: "ds-1",
      analysis_id: "an-1",
      validated_sql: true,
      executed: true,
    },
    metadata: {
      row_count: 1,
      column_count: 1,
      execution_time_ms: 5,
      truncated: false,
      quality: "complete",
      warnings: [],
    },
    clarification_question: null,
    error: null,
    ...overrides,
  };
}

describe("analysis page — durable retrieval", () => {
  it("loads a persisted analysis from the backend", async () => {
    getAnalysisMock.mockResolvedValue(completedAnalysis());

    render(<AnalysisPage />);

    expect(
      await screen.findByRole("heading", { name: "What is total revenue?" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Total revenue is 450.")).toBeInTheDocument();
    expect(getAnalysisMock).toHaveBeenCalledWith("id-1");
  });

  it("shows a loading skeleton while the request is in flight", () => {
    getAnalysisMock.mockReturnValue(new Promise(() => {}));

    const { container } = render(<AnalysisPage />);

    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
  });

  it("shows a not-found state for a missing analysis", async () => {
    getAnalysisMock.mockRejectedValue({
      status: 404,
      code: "ANALYSIS_NOT_FOUND",
      friendlyMessage: "That analysis doesn't exist anymore.",
    });

    render(<AnalysisPage />);

    expect(await screen.findByText("Analysis not found")).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "What is total revenue?" }),
    ).not.toBeInTheDocument();
  });

  it("shows a recoverable error and retries the fetch", async () => {
    getAnalysisMock
      .mockRejectedValueOnce({
        status: 500,
        friendlyMessage: "Something went wrong on our side. Please try again.",
      })
      .mockResolvedValueOnce(completedAnalysis());

    render(<AnalysisPage />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Something went wrong on our side.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(
      await screen.findByRole("heading", { name: "What is total revenue?" }),
    ).toBeInTheDocument();
    expect(getAnalysisMock).toHaveBeenCalledTimes(2);
  });

  it("keeps showing cached content when the refresh fails", async () => {
    getCachedAnalysisMock.mockReturnValue(completedAnalysis());
    getAnalysisMock.mockRejectedValue({
      status: 0,
      code: "NETWORK_ERROR",
      friendlyMessage: "Network request failed.",
    });

    render(<AnalysisPage />);

    expect(screen.getByRole("heading", { name: "What is total revenue?" })).toBeInTheDocument();
    expect(
      await screen.findByText(/showing the last saved copy/i),
    ).toBeInTheDocument();
  });

  it("refreshes cached content from the backend", async () => {
    getCachedAnalysisMock.mockReturnValue(
      completedAnalysis({ question: "Cached question" }),
    );
    getAnalysisMock.mockResolvedValue(
      completedAnalysis({ question: "Fresh question" }),
    );

    render(<AnalysisPage />);

    expect(
      await screen.findByRole("heading", { name: "Fresh question" }),
    ).toBeInTheDocument();
  });
});

describe("conversation page", () => {
  function conversation() {
    return {
      id: "conv-1",
      dataset_id: "ds-1",
      title: "Revenue thread",
      created_at: "2026-09-30T10:00:00",
      updated_at: "2026-09-30T10:01:00",
      messages: [
        { id: "m1", role: "user", content: "What is total revenue?", analysis_id: null, created_at: "" },
        { id: "m2", role: "assistant", content: "Total revenue is 750.", analysis_id: "an-9", created_at: "" },
      ],
    };
  }

  it("renders the conversation history with both roles", async () => {
    getConversationMock.mockResolvedValue(conversation());
    render(<ConversationPage />);

    await waitFor(() =>
      expect(screen.getByText("What is total revenue?")).toBeInTheDocument(),
    );
    expect(screen.getByText("Total revenue is 750.")).toBeInTheDocument();
    expect(screen.getByText("Revenue thread")).toBeInTheDocument();
  });

  it("sends a follow-up and appends the optimistic bubble", async () => {
    // The page refreshes history after the turn resolves, so the second GET
    // returns the server-side record of the new messages.
    getConversationMock
      .mockResolvedValueOnce(conversation())
      .mockResolvedValueOnce({
        ...conversation(),
        messages: [
          ...conversation().messages,
          { id: "m3", role: "user", content: "And by region?", analysis_id: null, created_at: "" },
          { id: "m4", role: "assistant", content: "Here it is.", analysis_id: null, created_at: "" },
        ],
      });
    postMessageMock.mockResolvedValue({
      message: { id: "m3", role: "user", content: "And by region?", analysis_id: null, created_at: "" },
      assistant_message: { id: "m4", role: "assistant", content: "Here it is.", analysis_id: null, created_at: "" },
      analysis: null,
      needs_clarification: false,
    });

    render(<ConversationPage />);
    await waitFor(() =>
      expect(screen.getByText("What is total revenue?")).toBeInTheDocument(),
    );

    fireEvent.change(screen.getByLabelText("Ask a business question"), {
      target: { value: "And by region?" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit question" }));

    await waitFor(() =>
      expect(postMessageMock).toHaveBeenCalledWith("conv-1", "And by region?", "ds-1"),
    );
    await waitFor(() =>
      expect(screen.getByText("Here it is.")).toBeInTheDocument(),
    );
    expect(screen.getByText("And by region?")).toBeInTheDocument();
  });
});
