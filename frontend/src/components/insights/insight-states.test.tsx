import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import {
  flattenInsights,
  InsightList,
} from "@/components/insights/insight-components";
import type { BusinessInsightResponse, Insight } from "@/lib/types";

function insight(partial: Partial<Insight>): Insight {
  return {
    type: "fact",
    title: "t",
    statement: "s",
    evidence: { columns: [], values: {}, calculation: null },
    confidence: 0.9,
    limitations: [],
    ...partial,
  };
}

describe("InsightList", () => {
  it("orders facts before observations before possible drivers", () => {
    const insights: Insight[] = [
      insight({ type: "possible_driver", statement: "driver claim" }),
      insight({ type: "observation", statement: "observed pattern" }),
      insight({ type: "fact", statement: "verified fact" }),
    ];
    render(<InsightList insights={insights} />);
    const statements = screen
      .getAllByText(/claim|pattern|fact/)
      .map((el) => el.textContent);
    expect(statements.indexOf("verified fact")).toBeLessThan(
      statements.indexOf("observed pattern"),
    );
    expect(statements.indexOf("observed pattern")).toBeLessThan(
      statements.indexOf("driver claim"),
    );
  });

  it("renders possible drivers with their limitation, never as causes", () => {
    render(
      <InsightList
        insights={[
          insight({
            type: "possible_driver",
            statement: "West decline may be associated with churn.",
            limitations: ["This is an observed association, not a proven cause."],
            confidence: 0.62,
          }),
        ]}
      />,
    );
    expect(screen.getByText(/West decline may be associated/i)).toBeInTheDocument();
    expect(screen.getByText(/observed association, not a proven cause/i)).toBeInTheDocument();
    expect(screen.getByText(/Moderate confidence/i)).toBeInTheDocument();
    // Confidence is never rendered as a percentage.
    expect(screen.queryByText(/62%/)).not.toBeInTheDocument();
  });

  it("uses a default limitation when the backend sends none", () => {
    render(
      <InsightList
        insights={[insight({ type: "possible_driver", limitations: [] })]}
      />,
    );
    expect(screen.getByText(/observed association, not a proven cause/i)).toBeInTheDocument();
  });

  it("renders nothing for an empty list", () => {
    const { container } = render(<InsightList insights={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("flattenInsights", () => {
  it("merges key_insights and possible_drivers; tolerates null", () => {
    const response: BusinessInsightResponse = {
      summary: "",
      generated: true,
      key_insights: [insight({ statement: "one" }), insight({ statement: "two" })],
      possible_drivers: [insight({ statement: "driver", type: "possible_driver" })],
      suggested_analyses: [],
      limitations: [],
    };
    expect(flattenInsights(response).map((i) => i.statement)).toEqual([
      "one",
      "two",
      "driver",
    ]);
    expect(flattenInsights(null)).toEqual([]);
    expect(flattenInsights(undefined)).toEqual([]);
  });
});
