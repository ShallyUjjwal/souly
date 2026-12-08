"use client";

import * as React from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AnalysisPage from "./page";
import { api } from "@/lib/api";
import type { AnalysisResponse } from "@/lib/types";

// The page loads its record through the API module; every test supplies its own
// response, so only getAnalysis needs a mock.
vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    api: { ...actual.api, getAnalysis: vi.fn(), queryAnalysis: vi.fn() },
  };
});

function responseOverrides(overrides: Record<string, unknown> = {}) {
  const base: AnalysisResponse = {
    analysis_id: "an-1",
    status: "completed",
    question: "Q?",
    analysis_type: "kpi",
    confidence: 0.9,
    plan: null,
    sql: { query: "SELECT 1", validated: true },
    result: {
      columns: [{ name: "total", type: "numeric" }],
      rows: [{ total: "5" }],
      row_count: 1,
      truncated: false,
    },
    summary: null,
    visualization: null,
    insights: null,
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
      execution_time_ms: 3,
      truncated: false,
      quality: "complete",
      warnings: [],
    },
    clarification_question: null,
    error: null,
    ...overrides,
  };
  return base;
}

describe("AnalysisPage: failed-analysis error rendering", () => {
  const getAnalysis = vi.mocked(api.getAnalysis);

  beforeEach(() => {
    getAnalysis.mockReset();
  });

  const renderFailed = (overrides: Record<string, unknown> = {}) => {
    getAnalysis.mockResolvedValue(responseOverrides(overrides) as AnalysisResponse);
    render(<AnalysisPage />);
  };

  it("renders a friendly message for a backend AI_TIMEOUT code", async () => {
    renderFailed({
      status: "generation_failed",
      question: "A question",
      error: { code: "AI_TIMEOUT", message: "The AI provider timed out after 2 retries." },
    });
    await screen.findByText("Souly could not answer this yet");
    expect(
      screen.getByText(/The analysis took too long and was stopped/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/The AI provider timed out after/i)).not.toBeInTheDocument();
  });

  it("renders a friendly message for a backend AI_PROVIDER_ERROR code", async () => {
    renderFailed({
      status: "generation_failed",
      question: "A question",
      error: { code: "AI_PROVIDER_ERROR", message: "upstream 502 with provider detail" },
    });
    await screen.findByText("Souly could not answer this yet");
    expect(
      screen.getByText(/The AI provider hit an error/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/upstream 502 with provider detail/i)).not.toBeInTheDocument();
  });

  it("renders a friendly message for a backend AI_RATE_LIMITED code", async () => {
    renderFailed({
      status: "generation_failed",
      question: "A question",
      error: { code: "AI_RATE_LIMITED", message: "rate limited, retry after 2s" },
    });
    await screen.findByText("Souly could not answer this yet");
    expect(
      screen.getByText(/Souly is rate-limited on the AI provider right now/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/rate limited, retry after 2s/i)).not.toBeInTheDocument();
  });

  it("renders a friendly message for a backend AI_INVALID_RESPONSE code", async () => {
    renderFailed({
      status: "generation_failed",
      question: "A question",
      error: { code: "AI_INVALID_RESPONSE", message: "raw weird model output" },
    });
    await screen.findByText("Souly could not answer this yet");
    expect(
      screen.getByText(/The AI returned something unexpected/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/raw weird model output/i)).not.toBeInTheDocument();
  });

  it("renders a friendly message for a backend AI_GENERATION_FAILED code", async () => {
    renderFailed({
      status: "generation_failed",
      question: "A question",
      error: { code: "AI_GENERATION_FAILED", message: "internal generation trace" },
    });
    await screen.findByText("Souly could not answer this yet");
    expect(
      screen.getByText(/Souly couldn't generate a query for this question right now/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/internal generation trace/i)).not.toBeInTheDocument();
  });

  it("renders a friendly message for a backend SQL_VALIDATION_FAILED code", async () => {
    renderFailed({
      status: "validation_failed",
      question: "A question",
      sql: { query: "DELETE FROM t", validated: false, rejection_reasons: ["NON_READ_ONLY"] },
      error: { code: "SQL_VALIDATION_FAILED", message: "blocked: DELETE FROM t" },
    });
    await screen.findByText("Souly could not answer this yet");
    expect(
      screen.getByText(/The generated query was blocked by safety validation/i),
    ).toBeInTheDocument();
    // A raw backend detail must not leak.
    expect(screen.queryByText(/blocked: DELETE FROM t/i)).not.toBeInTheDocument();
  });

  it("renders the configured fallback for an unknown error code", async () => {
    renderFailed({
      status: "generation_failed",
      question: "A question",
      error: { code: "SOME_NEW_CODE", message: "sensitive internal detail" },
    });
    await screen.findByText("Souly could not answer this yet");
    expect(
      screen.getByText(/This question could not be completed against this dataset/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/sensitive internal detail/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/SOME_NEW_CODE/i)).not.toBeInTheDocument();
  });

  it("renders the safe fallback when no error is present", async () => {
    renderFailed({
      status: "generation_failed",
      question: "A question",
      error: null,
    });
    await screen.findByText("Souly could not answer this yet");
    expect(
      screen.getByText(/This question could not be completed against this dataset/i),
    ).toBeInTheDocument();
  });
});

describe("AnalysisPage: evidence source", () => {
  const getAnalysis = vi.mocked(api.getAnalysis);

  beforeEach(() => {
    getAnalysis.mockReset();
  });

  it("shows the dataset display name from the evidence payload", async () => {
    getAnalysis.mockResolvedValue(
      responseOverrides({
        evidence: {
          source: "dataset",
          dataset_id: "ds-1",
          dataset_name: "Sales",
          analysis_id: "an-1",
          validated_sql: true,
          executed: true,
        },
      }) as AnalysisResponse,
    );

    render(<AnalysisPage />);

    expect(await screen.findByText("Sales")).toBeInTheDocument();
  });

  it("keeps the em-dash fallback when the dataset name is absent", async () => {
    getAnalysis.mockResolvedValue(responseOverrides() as AnalysisResponse);

    render(<AnalysisPage />);

    const evidence = await screen.findByRole("region", { name: "Evidence" });
    expect(within(evidence).getByText("—")).toBeInTheDocument();
  });
});

describe("AnalysisPage: clarification resubmission failures", () => {
  const getAnalysis = vi.mocked(api.getAnalysis);
  const queryAnalysis = vi.mocked(api.queryAnalysis);

  beforeEach(() => {
    getAnalysis.mockReset();
    queryAnalysis.mockReset();
  });

  it("shows an error and keeps the typed answer when the resubmission fails", async () => {
    getAnalysis.mockResolvedValue(
      responseOverrides({
        dataset_id: "ds-1",
        status: "needs_clarification",
        clarification_question: "Which region?",
      }) as AnalysisResponse,
    );
    queryAnalysis.mockRejectedValue(new Error("network down"));
    render(<AnalysisPage />);

    const answer = await screen.findByLabelText("Your clarified question");
    fireEvent.change(answer, { target: { value: "North" } });
    fireEvent.click(screen.getByRole("button", { name: /run analysis/i }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/couldn't be started/i);
    // The user's answer must survive the failed submission.
    expect(answer).toHaveValue("North");
    expect(screen.getByRole("button", { name: /run analysis/i })).toBeEnabled();
  });
});

describe("AnalysisPage: existing analysis states still render", () => {
  const getAnalysis = vi.mocked(api.getAnalysis);

  beforeEach(() => {
    getAnalysis.mockReset();
  });

  it("renders a completed analysis with the verified badge", async () => {
    getAnalysis.mockResolvedValue(
      responseOverrides({
        status: "completed",
        summary: "Total revenue is 450.",
        sql: { query: "SELECT 1", validated: true, executed_query: "SELECT 1" },
        evidence: { source: "dataset", dataset_id: "ds-1", analysis_id: "an-1", validated_sql: true, executed: true },
        result: {
          columns: [{ name: "total", type: "numeric" }],
          rows: [{ total: "450" }],
          row_count: 1,
          truncated: false,
        },
      }) as AnalysisResponse,
    );
    render(<AnalysisPage />);
    await screen.findByText("Analysis complete");
    expect(screen.getByText("Total revenue is 450.")).toBeInTheDocument();
    expect(screen.getByText(/SQL validated and executed/i)).toBeInTheDocument();
  });

  it("renders a needs_clarification analysis with the clarification form", async () => {
    getAnalysis.mockResolvedValue(
      responseOverrides({
        status: "needs_clarification",
        clarification_question: "Which region?",
      }) as AnalysisResponse,
    );
    render(<AnalysisPage />);
    await screen.findByText("One clarification needed");
    expect(screen.getByText("Which region?")).toBeInTheDocument();
  });
});
