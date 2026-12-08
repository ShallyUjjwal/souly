import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AnomalyPanel } from "@/components/datasets/anomaly-panel";
import type { DatasetProfileData } from "@/lib/types";

const detectAnomalies = vi.fn();

vi.mock("@/lib/api", () => ({
  api: { detectAnomalies: (...args: unknown[]) => detectAnomalies(...args) },
  ApiError: class ApiError extends Error {},
}));

function profile(): DatasetProfileData {
  return {
    dataset: {
      rows: 8,
      columns: 2,
      numeric_columns: 1,
      categorical_columns: 0,
      date_columns: 1,
      boolean_columns: 0,
      missing_value_count: 0,
      duplicate_row_count: 0,
      likely_measures: ["revenue"],
      likely_dimensions: [],
      likely_date_columns: ["month"],
      likely_identifiers: [],
    },
    quality: {
      missing_values: 0,
      duplicate_rows: 0,
      duplicate_percentage: 0,
      constant_columns: [],
      high_null_columns: [],
      high_cardinality_columns: [],
      suspected_mixed_type_columns: [],
    },
    column_profiles: [],
    generated_at: "2026-01-01T00:00:00Z",
  };
}

beforeEach(() => {
  detectAnomalies.mockReset();
});

describe("AnomalyPanel", () => {
  it("explains when the dataset has no usable time series", () => {
    render(<AnomalyPanel datasetId="ds-1" profile={null} />);
    expect(screen.getByText(/needs numeric and date columns/i)).toBeInTheDocument();
  });

  it("runs detection and labels the result as statistical, not causal", async () => {
    detectAnomalies.mockResolvedValue({
      dataset_id: "ds-1",
      metric: "revenue",
      time_column: "month",
      granularity: "month",
      method: "robust_zscore",
      points_analyzed: 8,
      baseline_value: 101.5,
      threshold: 3.5,
      anomalies: [
        {
          period: "2024-05-01",
          observed_value: 500,
          baseline_value: 101.5,
          deviation: 398.5,
          deviation_percentage: 392.61,
          direction: "above",
          score: 27,
          explanation: "A measured deviation, not a confirmed business problem.",
        },
      ],
      limitations: ["Deviations do not establish a cause."],
    });

    render(<AnomalyPanel datasetId="ds-1" profile={profile()} />);
    fireEvent.click(screen.getByRole("button", { name: /detect anomalies/i }));

    await waitFor(() => expect(detectAnomalies).toHaveBeenCalledTimes(1));
    expect(detectAnomalies).toHaveBeenCalledWith("ds-1", {
      metric: "revenue",
      time_column: "month",
      granularity: "month",
      method: "robust_zscore",
    });
    expect(await screen.findByText(/statistical, not causal/i)).toBeInTheDocument();
    expect(screen.getByText(/not a confirmed business problem/i)).toBeInTheDocument();
  });
});
