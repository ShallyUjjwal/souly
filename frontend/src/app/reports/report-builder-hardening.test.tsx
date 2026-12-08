import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

/**
 * Phase 2 (report builder stabilization): autosave that never silently drops
 * an edit, inline text/section editing with conflict detection, guarded
 * deletes, block moves that stay inside their section, one-request structure
 * apply, duplicate-analysis feedback, and KPI metric selection.
 */

const pushMock = vi.fn();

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
  addSection: vi.fn(),
  updateSection: vi.fn(),
  deleteSection: vi.fn(),
  reorderSections: vi.fn(),
  addBlock: vi.fn(),
  updateBlock: vi.fn(),
  deleteBlock: vi.fn(),
  reorderBlocks: vi.fn(),
  addAnalysisToReport: vi.fn(),
  listReportAnalyses: vi.fn(),
  generateReportSummary: vi.fn(),
  proposeReportStructure: vi.fn(),
  applyReportStructure: vi.fn(),
  listDatasets: vi.fn(),
  listDataModels: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
  useParams: () => ({ reportId: "r-1" }),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  ApiError: FakeApiError,
}));

vi.mock("recharts", async (importOriginal) => {
  const mod = await importOriginal<typeof import("recharts")>();
  return {
    ...mod,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  };
});

import ReportsPage from "@/app/reports/page";
import ReportBuilderPage from "@/app/reports/[reportId]/page";
import { ReportBlockView } from "@/components/reports/report-components";
import { SharedBlockView } from "@/components/reports/report-distribution";
import type { AnalysisResultData, ReportBlockRendered, ReportDetail, ReportSummary } from "@/lib/types";

const REPORT_STAMP = "2026-01-01T00:00:00.123456Z";
const SECTION_STAMP = "2026-01-01T00:00:01.000001Z";
const TEXT_STAMP = "2026-01-02T08:30:00.654321Z";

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

const twoMetricResult: AnalysisResultData = {
  columns: [
    { name: "total_revenue", type: "numeric" },
    { name: "order_count", type: "integer" },
  ],
  rows: [{ total_revenue: "1000", order_count: 21 }],
  row_count: 1,
  truncated: false,
};

function kpiBlock(partial: Partial<ReportBlockRendered> = {}): ReportBlockRendered {
  return block({
    id: "b-k",
    section_id: "s-1",
    block_type: "kpi",
    analysis_id: "an-1",
    title: "Totals",
    analysis: {
      analysis_id: "an-1",
      status: "completed",
      question: "What are the totals?",
      analysis_type: "kpi",
      sql: null,
      result: twoMetricResult,
      visualization: null,
      insights: null,
      summary: null,
    },
    ...partial,
  });
}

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
    { id: "s-1", title: "Revenue", description: null, position: 0, created_at: "", updated_at: SECTION_STAMP },
    { id: "s-2", title: "Margin", description: null, position: 1, created_at: "", updated_at: SECTION_STAMP },
  ],
  blocks: [
    block({
      id: "b-t",
      section_id: "s-1",
      position: 0,
      content: { body: "North generated 700 of revenue.", variant: "executive_summary" },
      updated_at: TEXT_STAMP,
    }),
    block({ id: "b-2", section_id: "s-1", position: 1, content: { body: "Second paragraph." } }),
    block({ id: "b-3", section_id: "s-2", position: 0, content: { body: "Margin note." } }),
  ],
  created_at: REPORT_STAMP,
  updated_at: REPORT_STAMP,
};

const summary: ReportSummary = {
  id: "r-1",
  name: "Q3 Review",
  description: null,
  status: "draft",
  source_label: "Sales",
  dataset_id: "ds-1",
  data_model_id: null,
  section_count: 2,
  block_count: 3,
  analysis_count: 0,
  created_at: REPORT_STAMP,
  updated_at: REPORT_STAMP,
};

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.getReport.mockResolvedValue(detail);
  apiMock.updateReport.mockImplementation(async (_id: string, input: { name?: string }) => ({
    ...detail,
    ...input,
    updated_at: "2026-01-03T00:00:00Z",
  }));
  apiMock.listReports.mockResolvedValue([summary]);
  apiMock.listDatasets.mockResolvedValue([]);
  apiMock.listDataModels.mockResolvedValue([]);
});

async function openEditor() {
  const view = render(<ReportBuilderPage />);
  await screen.findByLabelText("Report name");
  fireEvent.click(screen.getByRole("button", { name: /edit report/i }));
  return view;
}

// ------------------------------------------------------------ report metadata

describe("report name autosave", () => {
  it("saves a pending name edit when the user leaves before the debounce", async () => {
    const { unmount } = render(<ReportBuilderPage />);
    const name = await screen.findByLabelText("Report name");
    await waitFor(() => expect(name).toHaveValue("Q3 Review"));
    fireEvent.change(name, { target: { value: "Q3 Review (board)" } });
    unmount();
    expect(apiMock.updateReport).toHaveBeenCalledWith("r-1", {
      name: "Q3 Review (board)",
      description: null,
      expected_updated_at: REPORT_STAMP,
    });
  });

  it("refuses a blank name instead of silently reverting it", async () => {
    render(<ReportBuilderPage />);
    const name = await screen.findByLabelText("Report name");
    fireEvent.change(name, { target: { value: "   " } });
    expect(await screen.findByText(/a report name is required/i)).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 900));
    expect(apiMock.updateReport).not.toHaveBeenCalled();
    expect(name).toHaveValue("   ");
  });

  it("keeps the draft and explains a conflict when the report changed elsewhere", async () => {
    apiMock.updateReport.mockRejectedValue(
      new FakeApiError(409, "REPORT_EDIT_CONFLICT", "This report was changed somewhere else."),
    );
    render(<ReportBuilderPage />);
    const name = await screen.findByLabelText("Report name");
    fireEvent.change(name, { target: { value: "My new title" } });
    expect(await screen.findByText(/changed somewhere else/i, {}, { timeout: 2000 })).toBeInTheDocument();
    expect(name).toHaveValue("My new title");
    expect(screen.getByRole("button", { name: /reload latest/i })).toBeInTheDocument();
  });

  it("shows a failed save and saves the same edit on retry", async () => {
    apiMock.updateReport
      .mockRejectedValueOnce(new FakeApiError(503, "NETWORK_ERROR", "We couldn't reach the Souly backend."))
      .mockResolvedValue({ ...detail, name: "Retitled", updated_at: "2026-01-03T00:00:00Z" });
    render(<ReportBuilderPage />);
    const name = await screen.findByLabelText("Report name");
    fireEvent.change(name, { target: { value: "Retitled" } });
    expect(await screen.findByText(/couldn't reach the souly backend/i, {}, { timeout: 2000 })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /retry save/i }));
    await waitFor(() => expect(apiMock.updateReport).toHaveBeenCalledTimes(2));
    expect(apiMock.updateReport.mock.calls[1][1]).toMatchObject({ name: "Retitled" });
    await waitFor(() => expect(screen.queryByText(/couldn't reach the souly backend/i)).not.toBeInTheDocument());
  });
});

// ------------------------------------------------------------ text blocks

describe("inline text editing", () => {
  it("edits a text block and autosaves only the body with the block's version", async () => {
    apiMock.updateBlock.mockImplementation(async () => ({
      ...detail,
      blocks: detail.blocks.map((b) =>
        b.id === "b-t" ? { ...b, content: { body: "North led with 700.", variant: "executive_summary" }, updated_at: "2026-01-04T00:00:00Z" } : b,
      ),
    }));
    await openEditor();
    const editor = screen.getAllByLabelText("Edit text")[0];
    expect(editor).toHaveValue("North generated 700 of revenue.");
    fireEvent.change(editor, { target: { value: "North led with 700." } });
    await waitFor(() => expect(apiMock.updateBlock).toHaveBeenCalled(), { timeout: 2000 });
    expect(apiMock.updateBlock).toHaveBeenCalledWith("r-1", "b-t", {
      content: { body: "North led with 700." },
      expected_updated_at: TEXT_STAMP,
    });
  });

  it("saves a text edit when the user clicks Done before the debounce", async () => {
    apiMock.updateBlock.mockResolvedValue(detail);
    await openEditor();
    fireEvent.change(screen.getAllByLabelText("Edit text")[1], { target: { value: "Edited second." } });
    fireEvent.click(screen.getByRole("button", { name: /^done$/i }));
    expect(apiMock.updateBlock).toHaveBeenCalledWith(
      "r-1",
      "b-2",
      expect.objectContaining({ content: { body: "Edited second." } }),
    );
  });

  it("does not save empty text and says why", async () => {
    await openEditor();
    fireEvent.change(screen.getAllByLabelText("Edit text")[1], { target: { value: "  " } });
    expect(await screen.findByText(/text can't be empty/i)).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 900));
    expect(apiMock.updateBlock).not.toHaveBeenCalled();
  });

  it("keeps the local draft when the block was changed elsewhere", async () => {
    apiMock.updateBlock.mockRejectedValue(
      new FakeApiError(409, "REPORT_EDIT_CONFLICT", "This block was changed somewhere else."),
    );
    await openEditor();
    const editor = screen.getAllByLabelText("Edit text")[0];
    fireEvent.change(editor, { target: { value: "My careful wording." } });
    expect(await screen.findByText(/changed somewhere else/i, {}, { timeout: 2000 })).toBeInTheDocument();
    expect(editor).toHaveValue("My careful wording.");
  });
});

// ------------------------------------------------------------ sections

describe("sections", () => {
  it("renames a section inline with the section's version", async () => {
    apiMock.updateSection.mockResolvedValue({ ...detail.sections[0], title: "Revenue drivers" });
    await openEditor();
    fireEvent.click(screen.getByRole("button", { name: /rename section revenue/i }));
    const input = screen.getByLabelText("Section title");
    fireEvent.change(input, { target: { value: "Revenue drivers" } });
    fireEvent.keyDown(input, { key: "Enter" });
    await waitFor(() =>
      expect(apiMock.updateSection).toHaveBeenCalledWith("r-1", "s-1", {
        title: "Revenue drivers",
        expected_updated_at: SECTION_STAMP,
      }),
    );
    expect(await screen.findByRole("heading", { name: "Revenue drivers" })).toBeInTheDocument();
  });

  it("refuses a blank section title", async () => {
    await openEditor();
    fireEvent.click(screen.getByRole("button", { name: /rename section revenue/i }));
    const input = screen.getByLabelText("Section title");
    fireEvent.change(input, { target: { value: "   " } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(await screen.findByText(/a section title is required/i)).toBeInTheDocument();
    expect(apiMock.updateSection).not.toHaveBeenCalled();
  });

  it("asks before deleting a section and its blocks", async () => {
    apiMock.deleteSection.mockResolvedValue(undefined);
    await openEditor();
    fireEvent.click(screen.getByRole("button", { name: /delete section revenue/i }));
    const dialog = await screen.findByRole("dialog", { name: /delete section/i });
    expect(within(dialog).getByText(/2 blocks/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/analyses and datasets are not deleted/i)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: /cancel/i }));
    expect(apiMock.deleteSection).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /delete section revenue/i }));
    const again = await screen.findByRole("dialog", { name: /delete section/i });
    fireEvent.click(within(again).getByRole("button", { name: /^delete section$/i }));
    await waitFor(() => expect(apiMock.deleteSection).toHaveBeenCalledWith("r-1", "s-1"));
  });

  it("does not keep targeting a deleted active section (stage 7 browser E2E regression)", async () => {
    // s-1 is the active section when the report loads. After it is deleted the
    // next AI summary must not send its id (the backend answers 404
    // REPORT_SECTION_NOT_FOUND for a section that no longer exists).
    apiMock.deleteSection.mockResolvedValue(undefined);
    apiMock.generateReportSummary.mockResolvedValue({
      summary: "Revenue was 750.",
      block_id: "b-9",
      verified_values_used: ["750"],
    });
    await openEditor();
    apiMock.getReport.mockResolvedValue({
      ...detail,
      sections: detail.sections.filter((s) => s.id !== "s-1"),
      blocks: detail.blocks.filter((b) => b.section_id !== "s-1"),
    });
    fireEvent.click(screen.getByRole("button", { name: /delete section revenue/i }));
    const dialog = await screen.findByRole("dialog", { name: /delete section/i });
    fireEvent.click(within(dialog).getByRole("button", { name: /^delete section$/i }));
    await waitFor(() => expect(apiMock.deleteSection).toHaveBeenCalledWith("r-1", "s-1"));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: /delete section revenue/i })).not.toBeInTheDocument(),
    );

    fireEvent.click(screen.getByRole("button", { name: /executive summary/i }));
    await waitFor(() => expect(apiMock.generateReportSummary).toHaveBeenCalled());
    expect(apiMock.generateReportSummary).toHaveBeenCalledWith("r-1", null);
  });
});

// ------------------------------------------------------------ blocks

describe("block moves and removal", () => {
  it("moves a block only within its own section", async () => {
    apiMock.reorderBlocks.mockResolvedValue(detail);
    await openEditor();
    const ups = screen.getAllByRole("button", { name: "Move block up" });
    const downs = screen.getAllByRole("button", { name: "Move block down" });
    // b-t is first in Revenue; b-2 is last in Revenue; b-3 is alone in Margin.
    expect(ups[0]).toBeDisabled();
    expect(downs[1]).toBeDisabled();
    expect(ups[2]).toBeDisabled();
    expect(downs[2]).toBeDisabled();
    fireEvent.click(ups[1]);
    await waitFor(() => expect(apiMock.reorderBlocks).toHaveBeenCalledWith("r-1", ["b-2", "b-t", "b-3"]));
  });

  it("removes an analysis-backed block", async () => {
    apiMock.getReport.mockResolvedValue({ ...detail, blocks: [kpiBlock()] });
    apiMock.deleteBlock.mockResolvedValue(undefined);
    await openEditor();
    fireEvent.click(screen.getByRole("button", { name: /remove block/i }));
    await waitFor(() => expect(apiMock.deleteBlock).toHaveBeenCalledWith("r-1", "b-k"));
  });

  it("asks before removing a text block", async () => {
    apiMock.deleteBlock.mockResolvedValue(undefined);
    await openEditor();
    fireEvent.click(screen.getAllByRole("button", { name: /remove block/i })[1]);
    const dialog = await screen.findByRole("dialog", { name: /remove text/i });
    fireEvent.click(within(dialog).getByRole("button", { name: /^remove text$/i }));
    await waitFor(() => expect(apiMock.deleteBlock).toHaveBeenCalledWith("r-1", "b-2"));
  });

  it("tells the user when the analysis is already in the report", async () => {
    apiMock.listReportAnalyses.mockResolvedValue([
      { analysis_id: "an-1", question: "Totals?", analysis_type: "kpi", status: "completed", executed: true, created_at: "" },
    ]);
    apiMock.addAnalysisToReport.mockResolvedValue({ block: kpiBlock(), section_id: "s-1", already_present: true });
    await openEditor();
    fireEvent.click(screen.getByRole("button", { name: /^chart/i }));
    const dialog = await screen.findByRole("dialog", { name: /add analysis/i });
    fireEvent.click(within(dialog).getByRole("button", { name: /^add$/i }));
    expect(await screen.findByText(/already in this report/i)).toBeInTheDocument();
  });
});

// ------------------------------------------------------------ structure

describe("suggested structure", () => {
  const proposal = {
    proposal: {
      name: "Q3 Review",
      description: null,
      sections: [
        { title: "Performance", description: "How we did", analysis_ids: ["an-1", "an-2"] },
        { title: "Outlook", description: null, analysis_ids: [] },
      ],
    },
    available_analysis_count: 2,
  };

  it("applies the whole structure in one request", async () => {
    apiMock.proposeReportStructure.mockResolvedValue(proposal);
    apiMock.applyReportStructure.mockResolvedValue({
      report: {
        ...detail,
        sections: [...detail.sections, { id: "s-9", title: "Performance", description: null, position: 2, created_at: "", updated_at: "" }],
      },
      created_sections: 2,
      added_analyses: 1,
      skipped_analysis_ids: ["an-1"],
    });
    render(<ReportBuilderPage />);
    fireEvent.click(await screen.findByRole("button", { name: /suggest structure/i }));
    fireEvent.click(await screen.findByRole("button", { name: /apply structure/i }));
    await waitFor(() =>
      expect(apiMock.applyReportStructure).toHaveBeenCalledWith("r-1", {
        sections: [
          { title: "Performance", description: "How we did", analysis_ids: ["an-1", "an-2"] },
          { title: "Outlook", description: null, analysis_ids: [] },
        ],
        block_type: "analysis",
      }),
    );
    expect(apiMock.addSection).not.toHaveBeenCalled();
    expect(apiMock.addAnalysisToReport).not.toHaveBeenCalled();
    expect(await screen.findByRole("heading", { name: "Performance" })).toBeInTheDocument();
    expect(screen.getByText(/1 analysis was already in the report/i)).toBeInTheDocument();
  });

  it("keeps the proposal and the report unchanged when applying fails", async () => {
    apiMock.proposeReportStructure.mockResolvedValue(proposal);
    apiMock.applyReportStructure.mockRejectedValue(
      new FakeApiError(404, "ANALYSIS_NOT_FOUND", "An analysis in this structure no longer exists."),
    );
    render(<ReportBuilderPage />);
    fireEvent.click(await screen.findByRole("button", { name: /suggest structure/i }));
    fireEvent.click(await screen.findByRole("button", { name: /apply structure/i }));
    expect(await screen.findByText(/no longer exists/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /apply structure/i })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Performance" })).not.toBeInTheDocument();
  });
});

// ------------------------------------------------------------ KPI metric

describe("KPI metric selection", () => {
  it("lets the author pick which verified value a KPI shows", async () => {
    apiMock.getReport.mockResolvedValue({ ...detail, blocks: [kpiBlock()] });
    apiMock.updateBlock.mockResolvedValue({
      ...detail,
      blocks: [kpiBlock({ configuration: { metric: "order_count" } })],
    });
    await openEditor();
    fireEvent.change(screen.getByLabelText("KPI metric"), { target: { value: "order_count" } });
    await waitFor(() =>
      expect(apiMock.updateBlock).toHaveBeenCalledWith("r-1", "b-k", { configuration: { metric: "order_count" } }),
    );
    expect(await screen.findByText("21")).toBeInTheDocument();
  });

  it("renders the chosen metric of a multi-value result", () => {
    render(<ReportBlockView block={kpiBlock({ configuration: { metric: "total_revenue" } })} editMode={false} />);
    expect(screen.getByText("1000")).toBeInTheDocument();
    expect(screen.getByText("total_revenue")).toBeInTheDocument();
  });

  it("does not guess a value when no metric was chosen for a multi-value result", () => {
    render(<ReportBlockView block={kpiBlock()} editMode={false} />);
    expect(screen.getByText(/cannot be represented as one unambiguous verified value/i)).toBeInTheDocument();
  });

  it("shows the chosen metric on the shared report page", () => {
    render(
      <SharedBlockView
        block={{
          block_type: "kpi",
          title: "Totals",
          description: null,
          content: null,
          kpi_metric: "order_count",
          width: 1,
          position: 0,
          section_index: 0,
          analysis_available: true,
          analysis: {
            question: "What are the totals?",
            analysis_type: "kpi",
            result: twoMetricResult,
            visualization: null,
            insights: null,
            summary: null,
          },
        }}
      />,
    );
    expect(screen.getByText("21")).toBeInTheDocument();
    expect(screen.getByText("order_count")).toBeInTheDocument();
  });
});

// ------------------------------------------------------------ library

describe("report library delete", () => {
  it("asks for confirmation and explains what is kept", async () => {
    apiMock.deleteReport.mockResolvedValue(undefined);
    render(<ReportsPage />);
    fireEvent.click(await screen.findByRole("button", { name: /delete report q3 review/i }));
    const dialog = await screen.findByRole("dialog", { name: /delete report/i });
    expect(within(dialog).getByText(/datasets and analyses are not deleted/i)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: /cancel/i }));
    expect(apiMock.deleteReport).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /delete report q3 review/i }));
    const again = await screen.findByRole("dialog", { name: /delete report/i });
    await act(async () => {
      fireEvent.click(within(again).getByRole("button", { name: /^delete report$/i }));
    });
    await waitFor(() => expect(apiMock.deleteReport).toHaveBeenCalledWith("r-1"));
    await waitFor(() => expect(screen.queryByText("Q3 Review")).not.toBeInTheDocument());
  });
});
