import type { DatasetProfileSummary, DatasetQuality, ResultColumn, ResultValue } from "./types";

/**
 * Formatting helpers. Semantics rules:
 *  - No currency symbols anywhere: nothing in the backend establishes one.
 *  - Numeric values arrive as exact strings; parsing happens only for
 *    presentation (grouping/abbreviation), never for analysis.
 */

const integerFormatter = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 0,
});

export function formatInteger(value: number): string {
  return integerFormatter.format(value);
}

/** Compact form for large counts, e.g. 124820 -> "124.8K". */
export function formatCompact(value: number): string {
  if (Math.abs(value) >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(1)}M`;
  }
  if (Math.abs(value) >= 10_000) {
    return `${(value / 1_000).toFixed(1)}K`;
  }
  return integerFormatter.format(value);
}

/**
 * Format a numeric result value (exact string or number) for display.
 * Preserves the backend's exact value as text; adds grouping only when safe.
 */
export function formatNumericValue(value: string | number): string {
  if (typeof value === "number") return integerFormatter.format(value);
  const n = Number(value);
  if (Number.isNaN(n)) return value; // Not parseable — show as-is.
  const abs = Math.abs(n);
  if (abs !== 0 && (abs >= 1e15 || abs < 1e-6)) return value; // Keep exact form.
  const [intPart, decPart] = value.split(".");
  const grouped = integerFormatter.format(Number(intPart));
  return decPart !== undefined ? `${grouped}.${decPart}` : grouped;
}

/**
 * Pick the right display formatter for a result column.
 * Values print as the backend produced them (exact strings); never assumes a
 * currency and never invents a format hint the API does not send.
 */
export function formatResultValue(value: ResultValue, column: ResultColumn): string {
  if (value === null) return "—";
  if (column.type === "boolean") return value ? "true" : "false";
  if (column.type === "numeric" || column.type === "integer") {
    if (typeof value === "boolean") return value ? "true" : "false";
    return formatNumericValue(value as string | number);
  }
  return String(value);
}

/** Column-axis labels: prefer compact numbers, short dates, raw strings. */
export function formatAxisValue(value: string | number): string {
  if (typeof value === "number") return formatCompact(value);
  const asNumber = Number(value);
  if (!Number.isNaN(asNumber) && value.trim() !== "" && /^\d/.test(value)) {
    return formatCompact(asNumber);
  }
  return value.length > 12 ? `${value.slice(0, 11)}…` : value;
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function formatRelativeDate(iso: string): string {
  const then = new Date(iso).getTime();
  const diffDays = Math.floor((Date.now() - then) / 86_400_000);
  if (diffDays <= 0) return "Today";
  if (diffDays === 1) return "Yesterday";
  if (diffDays < 7) return `${diffDays} days ago`;
  return formatDate(iso);
}

export function formatDuration(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

/** Percent value that is already expressed 0-100 (e.g. null_percentage). */
export function formatHealthPercent(value: number): string {
  return `${value.toFixed(1)}%`;
}

/**
 * Dataset health tone derived from the backend profile: cell-level missing
 * percentage plus the profile's own duplicate percentage. Factual thresholds
 * only.
 */
export function profileHealthTone(
  quality: DatasetQuality,
  summary: DatasetProfileSummary,
): "good" | "ok" | "poor" {
  const totalCells = summary.rows * Math.max(summary.columns, 1);
  const missingPct =
    totalCells > 0 ? (quality.missing_values / totalCells) * 100 : 0;
  if (missingPct < 2 && quality.duplicate_percentage < 1) return "good";
  if (missingPct < 8 && quality.duplicate_percentage < 3) return "ok";
  return "poor";
}

/** Cell-level missing percentage for a profiled dataset (0-100). */
export function profileMissingPercent(
  quality: DatasetQuality,
  summary: DatasetProfileSummary,
): number {
  const totalCells = summary.rows * Math.max(summary.columns, 1);
  return totalCells > 0 ? (quality.missing_values / totalCells) * 100 : 0;
}
