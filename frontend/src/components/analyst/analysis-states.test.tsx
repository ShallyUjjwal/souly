import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import {
  AnalysisProgressSteps,
  AnalysisStatusBadge,
} from "@/components/analyst/analysis-status";

describe("AnalysisStatusBadge", () => {
  it.each([
    ["completed", "Analysis complete"],
    ["needs_clarification", "Needs clarification"],
    ["generation_failed", "Couldn't generate analysis"],
    ["validation_failed", "Validation failed"],
    ["execution_failed", "Execution failed"],
    ["executing", "Running query"],
  ] as const)("maps %s to a human label", (status, label) => {
    render(<AnalysisStatusBadge status={status} />);
    expect(screen.getByText(label)).toBeInTheDocument();
  });
});

describe("AnalysisProgressSteps", () => {
  it("shows the planning step active while pending", () => {
    render(<AnalysisProgressSteps status="pending" />);
    expect(screen.getByText("Planning analysis")).toBeInTheDocument();
    expect(screen.getByText("Validating SQL")).toBeInTheDocument();
    expect(screen.getByText("Running query")).toBeInTheDocument();
  });

  it("explains a validation failure in plain language", () => {
    render(<AnalysisProgressSteps status="validation_failed" />);
    expect(
      screen.getByText(/failed safety validation, so it was never run/i),
    ).toBeInTheDocument();
  });
});
