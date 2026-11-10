import type { CSSProperties } from "react";

/*
 * Centralized visualization tokens. Individual chart components never
 * hardcode colors — they read from here, which maps to the CSS variables in
 * globals.css. Series order is chosen for distinguishability.
 */
export const CHART_COLORS = [
  "var(--chart-1)",
  "var(--chart-2)",
  "var(--chart-3)",
  "var(--chart-4)",
  "var(--chart-5)",
  "var(--chart-6)",
  "var(--chart-7)",
  "var(--chart-8)",
] as const;

export function seriesColor(index: number): string {
  return CHART_COLORS[index % CHART_COLORS.length];
}

export const chartGridProps = {
  stroke: "var(--chart-grid)",
  strokeDasharray: "3 3",
  vertical: false,
} as const;

export const chartAxisProps = {
  stroke: "var(--chart-axis)",
  tick: { fill: "var(--chart-axis)", fontSize: 11 },
  tickLine: false,
  axisLine: { stroke: "var(--chart-grid)" },
} as const;

export const tooltipStyle: CSSProperties = {
  backgroundColor: "var(--surface)",
  border: "1px solid var(--border)",
  borderRadius: 8,
  fontSize: 12,
  boxShadow: "0 4px 12px rgba(0,0,0,0.08)",
  color: "var(--foreground)",
};

export const tooltipItemStyle: CSSProperties = {
  color: "var(--foreground)",
  padding: "2px 0",
};

export const tooltipLabelStyle: CSSProperties = {
  color: "var(--muted-foreground)",
  fontWeight: 500,
  marginBottom: 4,
};

export const ANIMATION_CONFIG = { duration: 400 } as const;
