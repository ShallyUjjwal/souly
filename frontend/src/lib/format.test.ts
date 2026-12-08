import { describe, expect, it } from "vitest";

import {
  countLabel,
  formatAxisValue,
  formatCompact,
  formatDateAxisLabels,
  formatInteger,
} from "@/lib/format";

describe("countLabel", () => {
  it("uses the singular for one and the plural otherwise", () => {
    expect(countLabel(1, "row")).toBe("1 row");
    expect(countLabel(2, "row")).toBe("2 rows");
    expect(countLabel(0, "row")).toBe("0 rows");
    expect(countLabel(1, "column")).toBe("1 column");
    expect(countLabel(3, "column")).toBe("3 columns");
    expect(countLabel(1, "worksheet")).toBe("1 worksheet");
    expect(countLabel(2, "worksheet")).toBe("2 worksheets");
  });

  it("accepts an irregular plural", () => {
    expect(countLabel(1, "analysis", "analyses")).toBe("1 analysis");
    expect(countLabel(4, "analysis", "analyses")).toBe("4 analyses");
  });

  it("keeps grouped and compact numbers", () => {
    expect(countLabel(1200, "row")).toBe("1,200 rows");
    expect(countLabel(1, "row", "rows", formatCompact)).toBe("1 row");
    expect(countLabel(12480, "row", "rows", formatCompact)).toBe("12.5K rows");
    expect(formatInteger(1200)).toBe("1,200");
  });
});

describe("formatDateAxisLabels", () => {
  it("renders monthly ISO dates as readable month labels", () => {
    expect(
      formatDateAxisLabels([
        "2024-01-01T00:00:00",
        "2024-02-01T00:00:00",
        "2024-03-01T00:00:00",
      ]),
    ).toEqual(["Jan 2024", "Feb 2024", "Mar 2024"]);
  });

  it("does not shift the month for an offset timestamp", () => {
    expect(
      formatDateAxisLabels([
        "2024-01-01T23:30:00-05:00",
        "2024-02-01T00:30:00+05:00",
      ]),
    ).toEqual(["Jan 2024", "Feb 2024"]);
  });

  it("leaves daily values in their existing day form", () => {
    const values = ["2024-01-01", "2024-01-02", "2024-01-03"];
    expect(formatDateAxisLabels(values)).toEqual(values.map(formatAxisValue));
  });

  it("leaves yearly values in their existing form", () => {
    const values = ["2024-01-01", "2025-01-01", "2026-01-01"];
    expect(formatDateAxisLabels(values)).toEqual(values.map(formatAxisValue));
  });

  it("preserves input order rather than sorting labels", () => {
    expect(
      formatDateAxisLabels(["2024-03-01", "2024-01-01", "2024-02-01"]),
    ).toEqual(["Mar 2024", "Jan 2024", "Feb 2024"]);
  });
});
