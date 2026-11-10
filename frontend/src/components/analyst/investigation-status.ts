import type { AnalystInvestigationSummary } from "@/lib/types";

/**
 * Shared status → badge mapping for AI Analyst investigations.
 *
 * Lives outside `app/analyst/page.tsx` because Next.js page modules may only
 * export the page component (plus framework fields); a named export there is
 * rejected by the generated `.next/types` page contract.
 */
export function statusBadgeVariant(
  status: AnalystInvestigationSummary["status"],
): "default" | "accent" | "success" | "warning" | "destructive" | "outline" {
  switch (status) {
    case "completed":
      return "success";
    case "running":
    case "planning":
      return "accent";
    case "failed":
      return "destructive";
    case "paused":
    case "waiting_for_clarification":
      return "warning";
    case "cancelled":
      return "outline";
    default:
      return "default";
  }
}
