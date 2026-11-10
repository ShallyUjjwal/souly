import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { EmptyState } from "./feedback";
import { MetricCard } from "./metric-card";
import { PageHeader } from "./page-header";
import { StatusBadge } from "./status-badge";

describe("design system primitives", () => {
  it("renders a factual metric without a fabricated trend", () => {
    render(
      <MetricCard
        label="Datasets"
        value="12"
        detail="9 ready to analyze"
        icon={<span aria-hidden>DB</span>}
      />,
    );

    expect(screen.getByText("Datasets")).toBeInTheDocument();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("9 ready to analyze")).toBeInTheDocument();
    expect(screen.queryByText(/\+\d+%/)).not.toBeInTheDocument();
  });

  it("renders explicit verified and suggestion states", () => {
    const { rerender } = render(<StatusBadge status="verified" />);
    expect(screen.getByText("Verified")).toBeInTheDocument();

    rerender(<StatusBadge status="info" label="AI proposes" />);
    expect(screen.getByText("AI proposes")).toBeInTheDocument();
  });

  it("renders a useful empty state", () => {
    render(
      <EmptyState
        title="No reports yet"
        description="Create a report from a completed analysis."
      />,
    );

    expect(screen.getByText("No reports yet")).toBeInTheDocument();
    expect(
      screen.getByText("Create a report from a completed analysis."),
    ).toBeInTheDocument();
  });

  it("renders a page heading and description", () => {
    render(
      <PageHeader
        eyebrow="Workspace overview"
        title="Good afternoon."
        description="A calm view of your workspace."
      />,
    );

    expect(
      screen.getByRole("heading", { level: 1, name: "Good afternoon." }),
    ).toBeInTheDocument();
    expect(screen.getByText("Workspace overview")).toBeInTheDocument();
  });
});
