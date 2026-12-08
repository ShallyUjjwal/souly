import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, fireEvent, within } from "@testing-library/react";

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
  listReports: vi.fn(),
  createReport: vi.fn(),
  getReport: vi.fn(),
  updateReport: vi.fn(),
  deleteReport: vi.fn(),
  duplicateReport: vi.fn(),
  addSection: vi.fn(),
  updateSection: vi.fn(),
  deleteSection: vi.fn(),
  reorderSections: vi.fn(),
  addBlock: vi.fn(),
  updateBlock: vi.fn(),
  deleteBlock: vi.fn(),
  reorderBlocks: vi.fn(),
  addAnalysisToReport: vi.fn(),
  removeAnalysisFromReport: vi.fn(),
  listReportAnalyses: vi.fn(),
  generateReportSummary: vi.fn(),
  proposeReportStructure: vi.fn(),
  applyReportStructure: vi.fn(),
  listDatasets: vi.fn(),
  listDataModels: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, assign: vi.fn() }),
  useParams: () => ({ reportId: "r-1" }),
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

import ReportsPage from "@/app/reports/page";
import ReportBuilderPage from "@/app/reports/[reportId]/page";
import {
  AddToReportDialog,
  AnalysisPickerDialog,
  ReportBlockView,
  ReportCard,
} from "@/components/reports/report-components";
import type { AvailableAnalysis, ReportBlockRendered, ReportDetail, ReportSummary } from "@/lib/types";

const summary: ReportSummary = {
  id: "r-1",
  name: "Q3 Review",
  description: null,
  status: "draft",
  source_label: "Sales",
  dataset_id: "ds-1",
  data_model_id: null,
  section_count: 1,
  block_count: 2,
  analysis_count: 2,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const detail: ReportDetail = {
  id: "r-1",
  name: "Q3 Review",
  description: null,
  status: "draft",
  source_label: "Sales",
  dataset_id: "ds-1",
  data_model_id: null,
  dataset_name: "Sales",
  source_updated_at: null,
  sections: [
    {
      id: "s-1",
      title: "Revenue",
      description: null,
      position: 0,
      created_at: "",
      updated_at: "",
    },
  ],
  blocks: [
    {
      id: "b-1",
      report_id: "r-1",
      section_id: "s-1",
      block_type: "kpi",
      analysis_id: "an-1",
      title: "Total revenue",
      description: null,
      content: null,
      position: 0,
      width: 1,
      configuration: null,
      created_at: "",
      updated_at: "",
      analysis_available: true,
      summary: null,
      summary_source_analysis_id: null,
      key_observation: null,
      evidence: [],
      source_question: null,
      analysis: {
        analysis_id: "an-1",
        status: "completed",
        question: "What is total revenue?",
        analysis_type: "kpi",
        sql: null,
        result: {
          columns: [{ name: "total_revenue", type: "numeric" }],
          rows: [{ total_revenue: "750" }],
          row_count: 1,
          truncated: false,
        },
        visualization: null,
        insights: null,
        summary: "Total revenue is 750.",
      },
    },
  ],
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function block(partial: Partial<ReportBlockRendered>): ReportBlockRendered {
  return {
    id: "b-x",
    report_id: "r-1",
    section_id: null,
    block_type: "text",
    analysis_id: null,
    title: null,
    description: null,
    content: null,
    position: 0,
    width: 1,
    configuration: null,
    created_at: "",
    updated_at: "",
    analysis: null,
    analysis_available: true,
    summary: null,
    summary_source_analysis_id: null,
    key_observation: null,
    evidence: [],
    source_question: null,
    ...partial,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  pushMock.mockReset();
  apiMock.getReport.mockResolvedValue(detail);
  apiMock.updateReport.mockResolvedValue(detail);
  apiMock.getReport.mockResolvedValue(detail);
  apiMock.listReports.mockResolvedValue([summary]);
  apiMock.listDatasets.mockResolvedValue([]);
  apiMock.listDataModels.mockResolvedValue([]);
});

describe("ReportsPage (library)", () => {
  it("lists reports as cards", async () => {
    render(<ReportsPage />);
    expect(await screen.findByText("Q3 Review")).toBeInTheDocument();
    expect(screen.getByText("Sales")).toBeInTheDocument();
    expect(screen.getByText("1 sections · 2 blocks")).toBeInTheDocument();
  });

  it("creates a report for a dataset and navigates to the builder", async () => {
    apiMock.createReport.mockResolvedValue({ ...detail, id: "r-new" });
    apiMock.listDatasets.mockResolvedValue([
      { id: "ds-1", name: "Sales", status: "ready" },
    ]);
    render(<ReportsPage />);
    fireEvent.click(await screen.findByRole("button", { name: /new report/i }));
    const nameInput = await screen.findByLabelText("Report name");
    fireEvent.change(nameInput, { target: { value: "Board pack" } });
    fireEvent.click(screen.getByRole("button", { name: /create report/i }));
    await waitFor(() => expect(apiMock.createReport).toHaveBeenCalled());
    expect(apiMock.createReport.mock.calls[0][0]).toMatchObject({
      name: "Board pack",
      dataset_id: "ds-1",
      data_model_id: null,
    });
    await waitFor(() => expect(pushMock).toHaveBeenCalledWith("/reports/r-new"));
  });

  it("deletes a report from the library after confirmation", async () => {
    apiMock.deleteReport.mockResolvedValue(undefined);
    render(<ReportsPage />);
    fireEvent.click(await screen.findByRole("button", { name: /delete report q3 review/i }));
    const dialog = await screen.findByRole("dialog", { name: /delete report/i });
    fireEvent.click(within(dialog).getByRole("button", { name: /^delete report$/i }));
    await waitFor(() => expect(apiMock.deleteReport).toHaveBeenCalledWith("r-1"));
    await waitFor(() =>
      expect(screen.queryByText("Q3 Review")).not.toBeInTheDocument(),
    );
  });
});

describe("ReportBuilderPage", () => {
  it("renders the document: sections, blocks, and the verified KPI value", async () => {
    render(<ReportBuilderPage />);
    const nameInput = await screen.findByLabelText("Report name");
    await waitFor(() => expect(nameInput).toHaveValue("Q3 Review"));
    expect(screen.getByRole("heading", { name: "Revenue" })).toBeInTheDocument();
    expect(screen.getByText("Total revenue")).toBeInTheDocument();
    expect(screen.getByText("750")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /open analysis/i })).toHaveAttribute(
      "href",
      "/analysis/an-1",
    );
  });

  it("autosaves the name after the debounce", async () => {
    render(<ReportBuilderPage />);
    const nameInput = await screen.findByLabelText("Report name");
    fireEvent.change(nameInput, { target: { value: "Q3 Review (final)" } });
    await waitFor(
      () => expect(apiMock.updateReport).toHaveBeenCalled(),
      { timeout: 2000 },
    );
    expect(apiMock.updateReport).toHaveBeenCalledWith(
      "r-1",
      expect.objectContaining({ name: "Q3 Review (final)" }),
    );
  });

  it("shows the Analysis unavailable state for a severed block", async () => {
    apiMock.getReport.mockResolvedValue({
      ...detail,
      blocks: [
        {
          ...detail.blocks[0],
          analysis_id: null,
          analysis_available: false,
          analysis: null,
        },
      ],
    });
    render(<ReportBuilderPage />);
    expect(await screen.findByText("Analysis unavailable")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /open analysis/i })).not.toBeInTheDocument();
  });

  it("edit mode reveals the palette; picking an analysis-backed type opens the picker", async () => {
    apiMock.listReportAnalyses.mockResolvedValue([
      {
        analysis_id: "an-2",
        question: "Revenue by region?",
        analysis_type: "aggregation",
        status: "completed",
        executed: true,
        created_at: "",
      } satisfies AvailableAnalysis,
    ]);
    render(<ReportBuilderPage />);
    fireEvent.click(await screen.findByRole("button", { name: /edit report/i }));
    fireEvent.click(await screen.findByRole("button", { name: /^chart/i }));
    const dialog = await screen.findByRole("dialog", { name: /add analysis/i });
    expect(dialog).toBeInTheDocument();
    expect(screen.getByText("Revenue by region?")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: /^add$/i }));
    await waitFor(() => expect(apiMock.addAnalysisToReport).toHaveBeenCalled());
    expect(apiMock.addAnalysisToReport).toHaveBeenCalledWith("r-1", {
      analysis_id: "an-2",
      block_type: "chart",
      section_id: "s-1",
    });
  });

  it("opens the analysis picker for a table and submits a table block", async () => {
    apiMock.listReportAnalyses.mockResolvedValue([
      {
        analysis_id: "an-table",
        question: "Revenue by region?",
        analysis_type: "aggregation",
        status: "completed",
        executed: true,
        created_at: "",
      } satisfies AvailableAnalysis,
    ]);

    render(<ReportBuilderPage />);
    fireEvent.click(await screen.findByRole("button", { name: /edit report/i }));
    fireEvent.click(screen.getByRole("button", { name: /^table/i }));
    const dialog = await screen.findByRole("dialog", { name: /add analysis/i });
    fireEvent.click(within(dialog).getByRole("button", { name: /^add$/i }));

    await waitFor(() => expect(apiMock.addAnalysisToReport).toHaveBeenCalled());
    expect(apiMock.addAnalysisToReport).toHaveBeenCalledWith("r-1", {
      analysis_id: "an-table",
      block_type: "table",
      section_id: "s-1",
    });
  });

  it("generates an executive summary and refreshes the report", async () => {
    apiMock.generateReportSummary.mockResolvedValue({
      summary: "Revenue was 750.",
      block_id: "b-9",
      verified_values_used: ["750"],
    });
    render(<ReportBuilderPage />);
    fireEvent.click(await screen.findByRole("button", { name: /executive summary/i }));
    await waitFor(() => expect(apiMock.generateReportSummary).toHaveBeenCalledWith("r-1", "s-1"));
    await waitFor(() => expect(apiMock.getReport).toHaveBeenCalled());
  });

  it("applies an AI structure proposal by creating its sections", async () => {
    apiMock.proposeReportStructure.mockResolvedValue({
      proposal: {
        name: "Q3 Review",
        description: null,
        sections: [{ title: "Performance", analysis_ids: ["an-1"] }],
      },
      available_analysis_count: 2,
    });
    const sectionAfterAdd = {
      id: "s-2",
      title: "Performance",
      description: null,
      position: 1,
      created_at: "",
      updated_at: "",
    };
    apiMock.applyReportStructure.mockResolvedValue({
      report: { ...detail, sections: [...detail.sections, sectionAfterAdd] },
      created_sections: 1,
      added_analyses: 0,
      skipped_analysis_ids: ["an-1"],
    });

    render(<ReportBuilderPage />);
    fireEvent.click(await screen.findByRole("button", { name: /suggest structure/i }));
    fireEvent.click(await screen.findByRole("button", { name: /apply structure/i }));
    await waitFor(() =>
      expect(apiMock.applyReportStructure).toHaveBeenCalledWith("r-1", {
        sections: [{ title: "Performance", description: null, analysis_ids: ["an-1"] }],
        block_type: "analysis",
      }),
    );
    expect(await screen.findByRole("heading", { name: "Performance" })).toBeInTheDocument();
    expect(apiMock.addSection).not.toHaveBeenCalled();
  });

  it("adapts the section mutation response without corrupting report state", async () => {
    const section = {
      id: "s-2",
      title: "Margin",
      description: null,
      position: 1,
      created_at: "",
      updated_at: "",
    };
    apiMock.addSection.mockResolvedValue(section);

    render(<ReportBuilderPage />);
    fireEvent.click(await screen.findByRole("button", { name: /edit report/i }));
    fireEvent.change(screen.getByLabelText("New section title"), {
      target: { value: "Margin" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));

    expect(await screen.findByRole("heading", { name: "Margin" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Revenue" })).toBeInTheDocument();
    expect(apiMock.addSection).toHaveBeenCalledWith("r-1", { title: "Margin" });
  });

  it("keeps the report intact when a section rename fails", async () => {
    apiMock.updateSection.mockRejectedValue(
      new FakeApiError(500, "INTERNAL_SERVER_ERROR", "The change couldn't be saved."),
    );

    render(<ReportBuilderPage />);
    fireEvent.click(await screen.findByRole("button", { name: /edit report/i }));
    fireEvent.click(screen.getByRole("button", { name: /rename section revenue/i }));
    const input = screen.getByLabelText("Section title");
    fireEvent.change(input, { target: { value: "Renamed" } });
    fireEvent.keyDown(input, { key: "Enter" });

    await waitFor(() => expect(apiMock.updateSection).toHaveBeenCalled());
    expect(await screen.findByText("The change couldn't be saved.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Revenue" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Renamed" })).not.toBeInTheDocument();
    // The typed title is kept so the user can retry.
    expect(screen.getByLabelText("Section title")).toHaveValue("Renamed");
  });

  it("applies the server's reordered section list to the report", async () => {
    const second = {
      id: "s-2",
      title: "Margin",
      description: null,
      position: 1,
      created_at: "",
      updated_at: "",
    };
    apiMock.getReport.mockResolvedValue({
      ...detail,
      sections: [...detail.sections, second],
    });
    apiMock.reorderSections.mockResolvedValue([
      { ...second, position: 0 },
      { ...detail.sections[0], position: 1 },
    ]);

    render(<ReportBuilderPage />);
    fireEvent.click(await screen.findByRole("button", { name: /edit report/i }));
    fireEvent.click(screen.getByRole("button", { name: /move section revenue down/i }));

    await waitFor(() => expect(apiMock.reorderSections).toHaveBeenCalled());
    const headings = screen
      .getAllByRole("heading", { level: 2 })
      .map((heading) => heading.textContent);
    expect(headings.indexOf("Margin")).toBeLessThan(headings.indexOf("Revenue"));
  });
});

describe("ReportBlockView", () => {
  it("renders a text block's presentation content", () => {
    render(
      <ReportBlockView
        block={block({ block_type: "text", content: { body: "Revenue held steady.", variant: "paragraph" } })}
        editMode={false}
      />,
    );
    expect(screen.getByText("Revenue held steady.")).toBeInTheDocument();
  });

  it("renders an executive-summary variant with emphasis styling", () => {
    render(
      <ReportBlockView
        block={block({ block_type: "text", content: { body: "Summary text.", variant: "executive_summary" } })}
        editMode={false}
      />,
    );
    expect(screen.getByText("Summary text.")).toBeInTheDocument();
  });

  it("does not present a dimension as the KPI value for a grouped result", () => {
    const analysis = detail.blocks[0].analysis!;
    render(
      <ReportBlockView
        block={block({
          block_type: "kpi",
          analysis_id: analysis.analysis_id,
          analysis: {
            ...analysis,
            result: {
              columns: [
                { name: "region", type: "string" },
                { name: "revenue", type: "numeric" },
              ],
              rows: [
                { region: "North", revenue: "100" },
                { region: "South", revenue: "200" },
              ],
              row_count: 2,
              truncated: false,
            },
          },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByText(/cannot be represented as one unambiguous/i)).toBeInTheDocument();
    expect(screen.queryByText("North")).not.toBeInTheDocument();
  });

  it("renders the single numeric measure for an unambiguous KPI", () => {
    const analysis = detail.blocks[0].analysis!;
    render(
      <ReportBlockView
        block={block({
          block_type: "kpi",
          analysis_id: analysis.analysis_id,
          analysis: {
            ...analysis,
            result: {
              columns: [
                { name: "region", type: "string" },
                { name: "revenue", type: "numeric" },
              ],
              rows: [{ region: "North", revenue: "100" }],
              row_count: 1,
              truncated: false,
            },
          },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByText("revenue")).toBeInTheDocument();
    expect(screen.getByText("100")).toBeInTheDocument();
    expect(screen.queryByText("North")).not.toBeInTheDocument();
  });

  it("shows a persisted prepared summary without a source id after reload", () => {
    const analysis = detail.blocks[0].analysis!;
    render(
      <ReportBlockView
        block={block({
          block_type: "analysis",
          analysis_id: analysis.analysis_id,
          analysis,
          summary: null,
          summary_source_analysis_id: null,
          content: { summary_text: "Persisted prepared summary." },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByText("Persisted prepared summary.")).toBeInTheDocument();
  });

  it("renders a title block from its content", () => {
    render(
      <ReportBlockView block={block({ block_type: "title", content: { text: "Overview" } })} editMode={false} />,
    );
    expect(screen.getByRole("heading", { name: "Overview" })).toBeInTheDocument();
  });

  it("renders a divider as a rule without a card", () => {
    const { container } = render(<ReportBlockView block={block({ block_type: "divider" })} editMode={false} />);
    expect(container.querySelector("hr")).toBeInTheDocument();
  });

  it("flags an analysis-backed block as unavailable when its analysis is gone", () => {
    render(
      <ReportBlockView
        block={block({ block_type: "chart", analysis_id: null, analysis_available: false, analysis: null })}
        editMode={false}
      />,
    );
    expect(screen.getByText("Analysis unavailable")).toBeInTheDocument();
    expect(
      screen.getByText(/no longer exists/i),
    ).toBeInTheDocument();
  });

  it("renders a table block with the analysis's real columns and rows", () => {
    render(
      <ReportBlockView
        block={block({
          block_type: "table",
          analysis_id: "an-t",
          analysis: {
            analysis_id: "an-t",
            status: "completed",
            question: "Revenue by region?",
            analysis_type: "aggregation",
            sql: null,
            result: {
              columns: [
                { name: "region", type: "string" },
                { name: "revenue", type: "numeric" },
              ],
              rows: [
                { region: "North", revenue: "1250.50" },
                { region: "South", revenue: "980" },
              ],
              row_count: 2,
              truncated: false,
            },
            visualization: null,
            insights: null,
            summary: null,
          },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByRole("columnheader", { name: "region" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "revenue" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "North" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "South" })).toBeInTheDocument();
    expect(screen.getByText("2 rows")).toBeInTheDocument();
  });

  it("shows the empty state when the analysis returned no rows", () => {
    render(
      <ReportBlockView
        block={block({
          block_type: "table",
          analysis_id: "an-t",
          analysis: {
            analysis_id: "an-t",
            status: "completed",
            question: "Revenue by region?",
            analysis_type: "aggregation",
            sql: null,
            result: {
              columns: [{ name: "region", type: "string" }],
              rows: [],
              row_count: 0,
              truncated: false,
            },
            visualization: null,
            insights: null,
            summary: null,
          },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByText("This analysis returned no rows.")).toBeInTheDocument();
  });

  it("shows a loading table while the referenced analysis is still executing", () => {
    render(
      <ReportBlockView
        block={block({
          block_type: "table",
          analysis_id: "an-t",
          analysis: {
            analysis_id: "an-t",
            status: "executing",
            question: "Revenue by region?",
            analysis_type: "aggregation",
            sql: null,
            result: null,
            visualization: null,
            insights: null,
            summary: null,
          },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByRole("status", { name: "Loading table" })).toBeInTheDocument();
  });

  it("reports a completed analysis with no result instead of inventing rows", () => {
    render(
      <ReportBlockView
        block={block({
          block_type: "table",
          analysis_id: "an-t",
          analysis: {
            analysis_id: "an-t",
            status: "completed",
            question: "Revenue by region?",
            analysis_type: "aggregation",
            sql: null,
            result: null,
            visualization: null,
            insights: null,
            summary: null,
          },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("This table could not be rendered");
  });

  it("flags a severed table block as unavailable", () => {
    render(
      <ReportBlockView
        block={block({ block_type: "table", analysis_id: null, analysis_available: false, analysis: null })}
        editMode={false}
      />,
    );
    expect(screen.getByText("Analysis unavailable")).toBeInTheDocument();
  });

  it("renders a possible_driver block with the not-a-cause framing", () => {
    render(
      <ReportBlockView
        block={block({
          block_type: "possible_driver",
          analysis_id: "an-1",
          analysis_available: true,
          analysis: {
            analysis_id: "an-1",
            status: "completed",
            question: "Why did revenue change?",
            analysis_type: "driver_analysis",
            sql: null,
            result: null,
            visualization: null,
            insights: {
              summary: "",
              key_insights: [],
              possible_drivers: [
                {
                  type: "possible_driver",
                  title: "Region mix",
                  statement: "North region growth may be associated with the increase.",
                  evidence: { columns: [], values: {}, calculation: null },
                  confidence: 0.6,
                  limitations: [],
                },
              ],
              suggested_analyses: [],
              limitations: [],
              generated: true,
            },
            summary: null,
          },
        })}
        editMode={false}
      />,
    );
    expect(screen.getByText(/may be associated/i)).toBeInTheDocument();
    expect(screen.getByText(/not a confirmed cause/i)).toBeInTheDocument();
  });
});

describe("ReportCard", () => {
  it("links to the builder and shows the status badge", () => {
    render(<ReportCard report={summary} />);
    const link = screen.getByRole("link", { name: /q3 review/i });
    expect(link).toHaveAttribute("href", "/reports/r-1");
    expect(screen.getByText("draft")).toBeInTheDocument();
  });
});

describe("AddToReportDialog", () => {
  it("filters reports to the dataset and adds the analysis to the chosen report", async () => {
    apiMock.listReports.mockResolvedValue([
      summary,
      { ...summary, id: "r-2", dataset_id: "ds-other", name: "Other" },
    ]);
    apiMock.addAnalysisToReport.mockResolvedValue({ block: detail.blocks[0], section_id: null });
    const onAdded = vi.fn();
    render(<AddToReportDialog datasetId="ds-1" analysisId="an-1" onAdded={onAdded} onClose={() => {}} />);
    expect(await screen.findByText("Q3 Review")).toBeInTheDocument();
    expect(screen.queryByText("Other")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await waitFor(() =>
      expect(apiMock.addAnalysisToReport).toHaveBeenCalledWith("r-1", { analysis_id: "an-1" }),
    );
    await waitFor(() => expect(onAdded).toHaveBeenCalledWith("Q3 Review"));
  });

  it("creates a new report when none exist for the dataset", async () => {
    apiMock.listReports.mockResolvedValue([{ ...summary, dataset_id: "ds-other" }]);
    apiMock.createReport.mockResolvedValue({ ...detail, id: "r-new", name: "Fresh" });
    apiMock.addAnalysisToReport.mockResolvedValue({ block: detail.blocks[0], section_id: null });
    const onAdded = vi.fn();
    render(<AddToReportDialog datasetId="ds-1" analysisId="an-1" onAdded={onAdded} onClose={() => {}} />);
    const nameInput = await screen.findByLabelText("New report name");
    fireEvent.change(nameInput, { target: { value: "Fresh" } });
    fireEvent.click(screen.getByRole("button", { name: /^add$/i }));
    await waitFor(() =>
      expect(apiMock.createReport).toHaveBeenCalledWith({ dataset_id: "ds-1", name: "Fresh" }),
    );
    await waitFor(() => expect(onAdded).toHaveBeenCalledWith("Fresh"));
  });
});

describe("AnalysisPickerDialog", () => {
  it("lists the report's available analyses and forwards the selection", async () => {
    apiMock.listReportAnalyses.mockResolvedValue([
      {
        analysis_id: "an-1",
        question: "What is total revenue?",
        analysis_type: "kpi",
        status: "completed",
        executed: true,
        created_at: "",
      },
    ]);
    const onAdd = vi.fn();
    render(<AnalysisPickerDialog reportId="r-1" onAdd={onAdd} onClose={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /^add$/i }));
    await waitFor(() =>
      expect(onAdd).toHaveBeenCalledWith(
        expect.objectContaining({ analysis_id: "an-1", question: "What is total revenue?" }),
      ),
    );
  });
});
