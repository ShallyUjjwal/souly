import Link from "next/link";
import { Database, FileText, GitBranch, LayoutGrid, MessageSquareText } from "lucide-react";

import { formatRelativeDate } from "@/lib/format";
import { EmptyState } from "@/components/ui/feedback";

export interface ActivityEvent {
  id: string;
  type: "dataset" | "analysis" | "report" | "dashboard" | "pipeline";
  title: string;
  meta: string;
  date: string;
  href: string;
}

const ICONS = {
  dataset: Database,
  analysis: MessageSquareText,
  report: FileText,
  dashboard: LayoutGrid,
  pipeline: GitBranch,
} as const;

export function ActivityFeed({ events }: { events: ActivityEvent[] }) {
  if (events.length === 0) {
    return (
      <EmptyState
        compact
        title="No activity yet"
        description="New datasets, analyses, dashboards and pipeline events will appear here as you work."
        className="m-4"
      />
    );
  }

  return (
    <ul className="space-y-0.5 px-2 py-2">
      {events.map((event) => {
        const Icon = ICONS[event.type];
        return (
          <li key={event.id}>
            <Link
              href={event.href}
              className="group flex items-start gap-3 rounded-control px-2.5 py-2.5 transition-colors hover:bg-surface-muted/70"
            >
              <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-md bg-surface-muted text-subtle-foreground">
                <Icon className="size-3" aria-hidden />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-xs font-medium text-foreground group-hover:text-accent">
                  {event.title}
                </span>
                <span className="mt-0.5 block truncate text-[11px] text-muted-foreground">
                  {event.meta}
                </span>
              </span>
              <time
                dateTime={event.date}
                className="shrink-0 pt-0.5 text-[10px] text-subtle-foreground"
              >
                {formatRelativeDate(event.date)}
              </time>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
