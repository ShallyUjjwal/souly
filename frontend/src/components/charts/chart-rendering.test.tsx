import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { VisualizationRenderer, derivedVisualizationType } from "@/components/charts/renderer";
import { DataTable } from "@/components/ui/data-table";
import type { AnalysisResultData } from "@/lib/types";

// ResponsiveContainer measures layout, which jsdom doesn't do; render children
// directly so the underlying chart surface is produced.
vi.mock("recharts", async (importOriginal) => {
  const mod = await importOriginal<typeof import("recharts")>();
  return {
    ...mod,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div data-testid="responsive-container">{children}</div>
    ),
  };
});

function result(partial: Partial<AnalysisResultData>): AnalysisResultData {
  return {
    columns: [{ name: "region", type: "string" }],
    rows: [{ region: "North" }],
    row_count: 1,
    truncated: false,
    ...partial,
  };
}

describe("VisualizationRenderer", () => {
  it("renders a KPI view for single-value numeric results", () => {
    render(
      <VisualizationRenderer
        type="kpi"
        result={result({
          columns: [{ name: "total_revenue", type: "numeric" }],
          rows: [{ total_revenue: "1234567.8900" }],
        })}
      />,
    );
    expect(screen.getByText("total_revenue")).toBeInTheDocument();
    // The exact decimal from the backend is preserved in display.
    expect(screen.getByText("1,234,567.8900")).toBeInTheDocument();
  });

  it("falls back to the data table for a table recommendation", () => {
    render(
      <VisualizationRenderer
        type="table"
        result={result({
          columns: [{ name: "region", type: "string" }],
          rows: [{ region: "North" }],
        })}
      />,
    );
    // Headers render lowercase text (uppercased by CSS, not by content).
    expect(screen.getByText("region")).toBeInTheDocument();
    expect(screen.getByText("North")).toBeInTheDocument();
  });

  it("renders a chart container element for a bar recommendation", () => {
    const { container } = render(
      <VisualizationRenderer
        type="bar"
        result={result({
          columns: [
            { name: "region", type: "string" },
            { name: "revenue", type: "numeric" },
          ],
          rows: [
            { region: "North", revenue: "250" },
            { region: "South", revenue: "320" },
          ],
        })}
      />,
    );
    // A chart view was chosen (not the table fallback).
    expect(screen.getByTestId("responsive-container")).toBeInTheDocument();
    expect(container.querySelector("table")).toBeNull();
  });
});

describe("derivedVisualizationType", () => {
  it("mirrors the backend's shape-based priority", () => {
    expect(
      derivedVisualizationType(
        result({
          columns: [{ name: "total", type: "numeric" }],
          rows: [{ total: "1" }],
        }),
      ),
    ).toBe("kpi");
    expect(
      derivedVisualizationType(
        result({
          columns: [
            { name: "month", type: "date" },
            { name: "revenue", type: "numeric" },
          ],
          row_count: 2,
        }),
      ),
    ).toBe("line");
    expect(
      derivedVisualizationType(
        result({
          columns: [
            { name: "region", type: "string" },
            { name: "revenue", type: "numeric" },
          ],
          row_count: 2,
        }),
      ),
    ).toBe("bar");
    expect(
      derivedVisualizationType(
        result({ columns: [{ name: "note", type: "string" }], row_count: 2 }),
      ),
    ).toBe("table");
  });
});

describe("DataTable", () => {
  it("prints numeric values exactly as the backend produced them", () => {
    render(
      <DataTable
        columns={[
          { name: "revenue", type: "numeric" },
          { name: "region", type: "string" },
        ]}
        rows={[{ revenue: "1250.5000000000", region: "North" }]}
      />,
    );
    expect(screen.getByText("1,250.5000000000")).toBeInTheDocument();
  });

  it("shows the truncation banner when the result was truncated", () => {
    render(
      <DataTable
        columns={[{ name: "id", type: "integer" }]}
        rows={[{ id: 1 }, { id: 2 }]}
        truncated
      />,
    );
    expect(screen.getByText(/larger result/i)).toBeInTheDocument();
  });

  it("renders the empty state for zero rows", () => {
    render(<DataTable columns={[{ name: "id", type: "integer" }]} rows={[]} />);
    expect(screen.getByText(/No matching records were found/i)).toBeInTheDocument();
  });

  it("renders null cells as an em dash", () => {
    render(
      <DataTable
        columns={[{ name: "value", type: "numeric" }]}
        rows={[{ value: null }]}
      />,
    );
    expect(screen.getByText("—")).toBeInTheDocument();
  });
});
