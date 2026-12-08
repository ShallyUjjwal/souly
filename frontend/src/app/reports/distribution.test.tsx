import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";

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
  exportReport: vi.fn(),
  reportExportDownloadUrl: vi.fn(),
  downloadReportExport: vi.fn(),
  getReportShare: vi.fn(),
  createReportShare: vi.fn(),
  revokeReportShare: vi.fn(),
  refreshReport: vi.fn(),
  createReportSchedule: vi.fn(),
  listReportSchedules: vi.fn(),
  updateReportSchedule: vi.fn(),
  deleteReportSchedule: vi.fn(),
  getSharedReport: vi.fn(),
  listReportAnalyses: vi.fn(),
  updateReport: vi.fn(),
}));

const pushMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
  useParams: vi.fn(() => ({ reportId: "r-1", token: "tok-abc" })),
}));

vi.mock("@/lib/api", () => ({
  api: apiMock,
  ApiError: FakeApiError,
}));

vi.mock("recharts", async (importOriginal) => {
  const mod = await importOriginal<typeof import("recharts")>();
  return {
    ...mod,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div data-testid="responsive-container">{children}</div>
    ),
  };
});

import ReportBuilderPage from "@/app/reports/[reportId]/page";
import SharedReportPage from "@/app/reports/shared/[token]/page";
import { ExportMenu, RefreshDialog, ScheduleDialog, ShareDialog } from "@/components/reports/report-distribution";
import type { ReportDetail, SharedReportPayload } from "@/lib/types";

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
    { id: "s-1", title: "Revenue", description: null, position: 0, created_at: "", updated_at: "" },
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

const sharedPayload: SharedReportPayload = {
  name: "Q3 Review",
  description: "A quarterly summary",
  source_label: "Sales",
  status: "final",
  sections: [{ title: "Revenue", description: null, position: 0 }],
  blocks: [
    {
      block_type: "kpi",
      title: "Total revenue",
      description: null,
      content: null,
      width: 1,
      position: 0,
      section_index: 0,
      analysis_available: true,
      analysis: {
        question: "What is total revenue?",
        analysis_type: "kpi",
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
    {
      block_type: "text",
      title: null,
      description: null,
      content: { body: "Revenue held steady.", variant: "paragraph" },
      width: 2,
      position: 1,
      section_index: null,
      analysis: null,
      analysis_available: true,
    },
  ],
  shared_at: "2026-10-01T00:00:00Z",
  branding: "Powered by Souly AI",
};

beforeEach(() => {
  vi.clearAllMocks();
  apiMock.getReport.mockResolvedValue(detail);
  apiMock.getReportShare.mockResolvedValue({ status: "none", url: null, created_at: null, revoked_at: null });
  apiMock.listReportSchedules.mockResolvedValue([]);
  apiMock.reportExportDownloadUrl.mockReturnValue("http://api/reports/r-1/exports/x");
  apiMock.downloadReportExport.mockResolvedValue({
    blob: new Blob(["%PDF-1.4"], { type: "application/pdf" }),
    filename: "Q3-Sales-Performance-2026-12-07.pdf",
  });
  // jsdom has no object URLs.
  URL.createObjectURL = vi.fn(() => "blob:souly-export");
  URL.revokeObjectURL = vi.fn();
  apiMock.getSharedReport.mockResolvedValue(sharedPayload);
});

// jsdom has no real downloads; stub anchor clicks without breaking render.
function stubDownloadClick() {
  return vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
}

describe("ExportMenu", () => {
  it("exports a PDF and shows success feedback", async () => {
    apiMock.exportReport.mockResolvedValue({ id: "x", status: "completed", format: "pdf" });
    const onDone = vi.fn();
    const clickSpy = stubDownloadClick();
    render(<ExportMenu report={detail} onDone={onDone} />);
    fireEvent.click(screen.getByRole("button", { name: /^export$/i }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /export pdf/i }));
    await waitFor(() => expect(apiMock.exportReport).toHaveBeenCalledWith("r-1", "pdf"));
    await waitFor(() => expect(onDone).toHaveBeenCalledWith(expect.stringMatching(/PDF generated successfully/i)));
    expect(clickSpy).toHaveBeenCalled();
  });

  it("shows a friendly error when export fails", async () => {
    apiMock.exportReport.mockRejectedValue(new FakeApiError(500, "PDF_RENDER_FAILED", "PDF generation failed on the server."));
    const onDone = vi.fn();
    render(<ExportMenu report={detail} onDone={onDone} />);
    fireEvent.click(screen.getByRole("button", { name: /^export$/i }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /export powerpoint/i }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeInTheDocument());
    expect(onDone).not.toHaveBeenCalled();
  });

  it("downloads with the workspace-aware API and the server's report-based filename", async () => {
    apiMock.exportReport.mockResolvedValue({ id: "x", status: "completed", format: "pdf" });
    const names: string[] = [];
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download);
    });
    render(<ExportMenu report={detail} onDone={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /^export$/i }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /export pdf/i }));
    await waitFor(() => expect(apiMock.downloadReportExport).toHaveBeenCalledWith("r-1", "x"));
    await waitFor(() => expect(clickSpy).toHaveBeenCalled());
    expect(names).toEqual(["Q3-Sales-Performance-2026-12-07.pdf"]);
    expect(URL.createObjectURL).toHaveBeenCalled();
  });

  it("falls back to a sanitized report name when the server sends no filename", async () => {
    apiMock.exportReport.mockResolvedValue({ id: "x", status: "completed", format: "pptx" });
    apiMock.downloadReportExport.mockResolvedValue({ blob: new Blob(["PK"]), filename: null });
    const names: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download);
    });
    render(<ExportMenu report={{ ...detail, name: 'Q3: "North" / South' }} onDone={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /^export$/i }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /export powerpoint/i }));
    await waitFor(() => expect(names).toEqual(["Q3-North-South.pptx"]));
  });

  it("shows an error, not a saved error page, when the download itself fails", async () => {
    apiMock.exportReport.mockResolvedValue({ id: "x", status: "completed", format: "pdf" });
    apiMock.downloadReportExport.mockRejectedValue(
      new FakeApiError(410, "REPORT_EXPORT_FAILED", "The exported file is no longer available."),
    );
    const onDone = vi.fn();
    const clickSpy = stubDownloadClick();
    render(<ExportMenu report={detail} onDone={onDone} />);
    fireEvent.click(screen.getByRole("button", { name: /^export$/i }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /export pdf/i }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/generated but could not be downloaded/i);
    expect(alert).toHaveTextContent(/no longer available/i);
    expect(clickSpy).not.toHaveBeenCalled();
    expect(onDone).not.toHaveBeenCalled();
    // The menu is usable again for a retry.
    expect(screen.getByRole("button", { name: /^export$/i })).toBeEnabled();
  });
});

describe("ShareDialog", () => {
  it("creates a link, shows the URL, copy, and disable", async () => {
    apiMock.createReportShare.mockResolvedValue({
      status: "active",
      url: "http://app/reports/shared/tok-123",
      created_at: "",
      revoked_at: null,
    });
    apiMock.revokeReportShare.mockResolvedValue({ status: "revoked", url: null, created_at: "", revoked_at: "" });
    render(<ShareDialog report={detail} onClose={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /create link/i }));
    const url = await screen.findByTestId("share-url");
    expect(url).toHaveTextContent("http://app/reports/shared/tok-123");
    // The internal report id must not appear (spec §44).
    expect(url.textContent).not.toContain("r-1");
    fireEvent.click(screen.getByRole("button", { name: /disable link/i }));
    await waitFor(() => expect(apiMock.revokeReportShare).toHaveBeenCalledWith("r-1"));
    await waitFor(() => expect(screen.getByText(/this report is private/i)).toBeInTheDocument());
  });

  it("shows the active link immediately when one exists", async () => {
    apiMock.getReportShare.mockResolvedValue({
      status: "active",
      url: "http://app/reports/shared/tok-9",
      created_at: "",
      revoked_at: null,
    });
    render(<ShareDialog report={detail} onClose={() => {}} />);
    expect(await screen.findByTestId("share-url")).toHaveTextContent("tok-9");
  });
});

describe("RefreshDialog", () => {
  it("confirms, runs, and lists per-analysis results", async () => {
    apiMock.refreshReport.mockResolvedValue({
      results: [
        { analysis_id: "a1", question: "Total revenue?", status: "updated", error: null },
        { analysis_id: "a2", question: "By region?", status: "failed", error: "regenerated query failed" },
      ],
      updated_count: 1,
      failed_count: 1,
      skipped_count: 0,
    });
    const onDone = vi.fn();
    render(<RefreshDialog reportId="r-1" onClose={() => {}} onDone={onDone} />);
    fireEvent.click(screen.getByRole("button", { name: /^refresh$/i }));
    await waitFor(() => expect(apiMock.refreshReport).toHaveBeenCalledWith("r-1"));
    expect(await screen.findByText("Total revenue?")).toBeInTheDocument();
    expect(screen.getByText(/updated/)).toBeInTheDocument();
    expect(screen.getByText(/regenerated query failed/)).toBeInTheDocument();
    await waitFor(() =>
      expect(onDone).toHaveBeenCalledWith(expect.stringMatching(/completed with issues — 1 updated, 1 failed/)),
    );
  });

  it("shows a friendly error on failure", async () => {
    apiMock.refreshReport.mockRejectedValue(
      new FakeApiError(503, "AI_NOT_CONFIGURED", "Refreshing requires Souly's AI engine, which is not configured on this server."),
    );
    render(<RefreshDialog reportId="r-1" onClose={() => {}} onDone={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /^refresh$/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/AI engine, which is not configured/i);
  });
});

describe("ScheduleDialog", () => {
  it("creates a weekly schedule and lists it", async () => {
    apiMock.createReportSchedule.mockResolvedValue({
      id: "sched-1",
      enabled: true,
      frequency: "weekly",
      time_of_day: "09:00",
      recipient_email: "owner@example.com",
      next_run_at: "2026-10-05T09:00:00Z",
    });
    apiMock.listReportSchedules
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([
        {
          id: "sched-1",
          enabled: true,
          frequency: "weekly",
          time_of_day: "09:00",
          recipient_email: "owner@example.com",
          next_run_at: "2026-10-05T09:00:00Z",
        },
      ]);
    render(<ScheduleDialog report={detail} onClose={() => {}} />);
    const email = await screen.findByLabelText(/send to/i);
    fireEvent.change(email, { target: { value: "owner@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: /save schedule/i }));
    await waitFor(() =>
      expect(apiMock.createReportSchedule).toHaveBeenCalledWith(
        "r-1",
        expect.objectContaining({ frequency: "weekly", recipient_email: "owner@example.com", time_of_day: "09:00" }),
      ),
    );
    expect(await screen.findByText(/owner@example.com/)).toBeInTheDocument();
  });
});

describe("ReportBuilderPage toolbar", () => {
  it("shows Export, Share, and More controls", async () => {
    render(<ReportBuilderPage />);
    await screen.findByLabelText("Report name");
    expect(screen.getByRole("button", { name: /^export$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^share$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^more$/i })).toBeInTheDocument();
  });
});

describe("SharedReportPage", () => {
  it("renders the sanitized public report with branding", async () => {
    render(<SharedReportPage />);
    expect(await screen.findByRole("heading", { name: "Q3 Review" })).toBeInTheDocument();
    expect(screen.getByText("Revenue held steady.")).toBeInTheDocument();
    expect(screen.getByText("750")).toBeInTheDocument();
    expect(screen.getByText("Powered by Souly AI")).toBeInTheDocument();
    expect(screen.getByText(/Source: Sales/)).toBeInTheDocument();
  });

  it("does not render a grouped dimension as the shared KPI value", async () => {
    const kpi = sharedPayload.blocks[0];
    apiMock.getSharedReport.mockResolvedValue({
      ...sharedPayload,
      blocks: [
        {
          ...kpi,
          analysis: {
            ...kpi.analysis!,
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
        },
      ],
    });
    render(<SharedReportPage />);
    expect(await screen.findByRole("heading", { name: "Q3 Review" })).toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.queryByText("North")).not.toBeInTheDocument();
  });

  it("shows the unavailable message for a dead token", async () => {
    apiMock.getSharedReport.mockRejectedValue(new FakeApiError(404, "SHARE_LINK_NOT_FOUND", "gone"));
    render(<SharedReportPage />);
    expect(
      await screen.findByText(/this report link is no longer available/i),
    ).toBeInTheDocument();
  });
});
