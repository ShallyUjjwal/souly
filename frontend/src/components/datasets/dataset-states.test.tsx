import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import {
  ColumnList,
  DatasetHealthCard,
  DatasetStatusBadge,
} from "@/components/datasets/dataset-components";
import type { DatasetProfileData } from "@/lib/types";

describe("DatasetStatusBadge", () => {
  it.each([
    ["ready", "Ready"],
    ["processing", "Processing"],
    ["failed", "Failed"],
  ] as const)("renders %s as %s", (status, label) => {
    render(<DatasetStatusBadge status={status} />);
    expect(screen.getByText(label)).toBeInTheDocument();
  });
});

function profile(quality: Partial<DatasetProfileData["quality"]>): DatasetProfileData {
  return {
    dataset: {
      rows: 100,
      columns: 3,
      numeric_columns: 1,
      categorical_columns: 1,
      date_columns: 1,
      boolean_columns: 0,
      missing_value_count: 60,
      duplicate_row_count: 5,
      likely_measures: ["revenue"],
      likely_dimensions: ["region"],
      likely_date_columns: ["day"],
      likely_identifiers: [],
    },
    quality: {
      missing_values: 60,
      duplicate_rows: 5,
      duplicate_percentage: 5.0,
      constant_columns: ["region"],
      high_null_columns: ["notes"],
      high_cardinality_columns: [],
      suspected_mixed_type_columns: [],
      ...quality,
    },
    column_profiles: [
      {
        name: "revenue",
        type: "numeric",
        role: "likely_measure",
        row_count: 100,
        non_null_count: 100,
        null_count: 0,
        null_percentage: 0,
        unique_count: 90,
        unique_percentage: 90,
        sample_values: [1, 2, 3],
      },
      {
        name: "notes",
        type: "string",
        role: "text",
        row_count: 100,
        non_null_count: 20,
        null_count: 80,
        null_percentage: 80,
        unique_count: 10,
        unique_percentage: 10,
        sample_values: ["a"],
      },
    ],
    generated_at: "2026-09-30T00:00:00",
  };
}

describe("DatasetHealthCard", () => {
  it("shows cell-level missing percentage and duplicate percentage", () => {
    render(<DatasetHealthCard profile={profile({})} />);
    // 60 missing cells / (100 rows * 3 cols) = 20.0%
    expect(screen.getByText("20.0%")).toBeInTheDocument();
    expect(screen.getByText("5.0%")).toBeInTheDocument();
  });

  it("surfaces quality flags as factual statements", () => {
    render(<DatasetHealthCard profile={profile({})} />);
    expect(screen.getByText(/"notes" is missing on a large share of rows/i)).toBeInTheDocument();
    expect(screen.getByText(/"region" has the same value on every row/i)).toBeInTheDocument();
    expect(screen.getByText(/5 duplicate rows \(5\.0%\)/i)).toBeInTheDocument();
  });

  it("shows the documented heuristic score when the profile provides one", () => {
    render(
      <DatasetHealthCard
        profile={profile({ quality_score: 72.5, quality_band: "fair" })}
      />,
    );
    expect(screen.getByText("Quality 73/100")).toBeInTheDocument();
  });

  it("renders no flag list when the profile is clean", () => {
    render(
      <DatasetHealthCard
        profile={profile({
          missing_values: 0,
          duplicate_rows: 0,
          duplicate_percentage: 0,
          constant_columns: [],
          high_null_columns: [],
          suspected_mixed_type_columns: [],
        })}
      />,
    );
    expect(screen.queryByText(/has the same value on every row/i)).not.toBeInTheDocument();
  });
});

describe("ColumnList", () => {
  it("renders profile rows with roles and missing-value warnings", () => {
    render(<ColumnList profile={profile({})} columns={[]} />);
    expect(screen.getByText("revenue")).toBeInTheDocument();
    // Roles render as icons (no text); the type and null warning are textual.
    expect(screen.getByText("numeric")).toBeInTheDocument();
    expect(screen.getByText(/Missing on 80\.0% of rows/)).toBeInTheDocument();
  });

  it("falls back to plain detail columns without a profile", () => {
    render(
      <ColumnList
        columns={[
          { name: "region", type: "string" },
          { name: "units", type: "integer" },
        ]}
      />,
    );
    expect(screen.getByText("region")).toBeInTheDocument();
    expect(screen.getByText("integer")).toBeInTheDocument();
    expect(screen.queryByText(/Missing on/)).not.toBeInTheDocument();
  });
});
