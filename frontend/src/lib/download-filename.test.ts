import { describe, expect, it } from "vitest";
import { filenameFromDisposition } from "@/lib/api";
import { fallbackExportName } from "@/components/reports/report-distribution";

describe("filenameFromDisposition", () => {
  it("prefers the RFC 5987 UTF-8 name", () => {
    expect(
      filenameFromDisposition(
        "attachment; filename=\"Resume-Q3-2026-12-07.pdf\"; filename*=UTF-8''R%C3%A9sum%C3%A9-Q3-2026-12-07.pdf",
      ),
    ).toBe("Résumé-Q3-2026-12-07.pdf");
  });

  it("falls back to the quoted ASCII name", () => {
    expect(filenameFromDisposition('attachment; filename="Q3-Board-Pack-2026-12-07.pdf"')).toBe(
      "Q3-Board-Pack-2026-12-07.pdf",
    );
  });

  it("ignores a malformed UTF-8 name and missing headers", () => {
    expect(filenameFromDisposition("attachment; filename=\"plain.pdf\"; filename*=UTF-8''%E0%A4%A")).toBe("plain.pdf");
    expect(filenameFromDisposition(null)).toBeNull();
    expect(filenameFromDisposition("attachment")).toBeNull();
  });
});

describe("fallbackExportName", () => {
  it("keeps letters and digits and replaces everything else", () => {
    expect(fallbackExportName("Résumé — Q3 ₹ Report", "pdf")).toBe("Résumé-Q3-Report.pdf");
    expect(fallbackExportName("Bad\r\nname/../x", "pptx")).toBe("Bad-name-..-x.pptx");
    expect(fallbackExportName("<<>>", "pdf")).toBe("report.pdf");
  });
});
