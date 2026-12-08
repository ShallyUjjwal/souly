"use client";

import * as React from "react";
import {
  ClipboardCheck,
  Compass,
  Database,
  FileText,
  GitBranch,
  HelpCircle,
  Home,
  History,
  LayoutGrid,
  Lightbulb,
  MessageSquareText,
  Network,
  Search,
  SearchCheck,
  Settings,
  Sparkles,
} from "lucide-react";

import { Modal } from "@/components/ui/overlays";
import { CommandBar, type CommandItem } from "@/components/ui/command-bar";

const ITEMS: CommandItem[] = [
  {
    id: "home",
    label: "Home",
    description: "Workspace overview and ask Souly",
    href: "/",
    group: "Workspace",
    icon: <Home aria-hidden />,
    keywords: "dashboard overview",
  },
  {
    id: "analyst",
    label: "AI Analyst",
    description: "Plan and run a bounded investigation",
    href: "/analyst",
    group: "Workspace",
    icon: <SearchCheck aria-hidden />,
    keywords: "investigation analysis",
  },
  {
    id: "datasets",
    label: "Data",
    description: "Upload, profile and explore data",
    href: "/datasets",
    group: "Workspace",
    icon: <Database aria-hidden />,
    keywords: "upload csv excel",
  },
  {
    id: "explore",
    label: "Explore",
    description: "Build a visual query and inspect its evidence",
    href: "/explore",
    group: "Workspace",
    icon: <Compass aria-hidden />,
    keywords: "chart visualization query dimensions measures",
  },
  {
    id: "reports",
    label: "Reports",
    description: "Compose evidence-backed reports",
    href: "/reports",
    group: "Workspace",
    icon: <FileText aria-hidden />,
    keywords: "export share",
  },
  {
    id: "reviews",
    label: "Reviews",
    description: "Human reviews of completed analyses",
    href: "/reviews",
    group: "Workspace",
    icon: <ClipboardCheck aria-hidden />,
    keywords: "human evaluate feedback rating",
  },
  {
    id: "dashboards",
    label: "Dashboards",
    description: "Arrange verified analysis cards",
    href: "/dashboard",
    group: "Workspace",
    icon: <LayoutGrid aria-hidden />,
    keywords: "board charts",
  },
  {
    id: "models",
    label: "Data models",
    description: "Relationships and derived datasets",
    href: "/models",
    group: "Workspace",
    icon: <Network aria-hidden />,
    keywords: "join relationship",
  },
  {
    id: "conversations",
    label: "Conversations",
    description: "Continue earlier analysis threads",
    href: "/conversations",
    group: "Workspace",
    icon: <MessageSquareText aria-hidden />,
    keywords: "chat history",
  },
  {
    id: "sources",
    label: "Sources",
    description: "Datasets and their original files",
    href: "/sources",
    group: "Data engineering",
    icon: <Database aria-hidden />,
    keywords: "connectors files",
  },
  {
    id: "pipelines",
    label: "Pipelines",
    description: "Ingestion pipeline health",
    href: "/pipelines",
    group: "Data engineering",
    icon: <GitBranch aria-hidden />,
    keywords: "processing ingestion",
  },
  {
    id: "runs",
    label: "Runs",
    description: "Dataset ingestion run history",
    href: "/runs",
    group: "Data engineering",
    icon: <History aria-hidden />,
    keywords: "jobs processing failures",
  },
  {
    id: "ask",
    label: "Ask Souly",
    description: "Ask a verified business question",
    href: "/ask",
    group: "Intelligence",
    icon: <Sparkles aria-hidden />,
    keywords: "ai copilot question",
  },
  {
    id: "insights",
    label: "Insights",
    description: "Recent evidence-backed observations",
    href: "/insights",
    group: "Intelligence",
    icon: <Lightbulb aria-hidden />,
    keywords: "trends anomalies findings",
  },
  {
    id: "settings",
    label: "Settings",
    description: "Account and workspace administration",
    href: "/settings",
    group: "Account",
    icon: <Settings aria-hidden />,
    keywords: "members roles profile",
  },
  {
    id: "help",
    label: "Help",
    description: "How Souly verifies an analysis",
    href: "/help",
    group: "Account",
    icon: <HelpCircle aria-hidden />,
    keywords: "documentation support evidence",
  },
];

export function CommandMenu() {
  const [open, setOpen] = React.useState(false);

  React.useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((value) => !value);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="hidden h-8 w-56 items-center gap-2 rounded-control border border-border bg-surface px-2.5 text-left text-xs text-subtle-foreground shadow-xs transition-colors hover:border-border-strong hover:text-muted-foreground md:flex"
        aria-label="Open quick find"
      >
        <Search className="size-3.5 shrink-0" aria-hidden />
        <span className="flex-1">Quick find</span>
        <kbd className="rounded border border-border bg-surface-muted px-1 py-0.5 font-mono text-[10px]">
          ⌘K
        </kbd>
      </button>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex size-8 items-center justify-center rounded-control text-muted-foreground transition-colors hover:bg-surface-muted hover:text-foreground md:hidden"
        aria-label="Open quick find"
      >
        <Search className="size-4" aria-hidden />
      </button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="Quick find"
        description="Jump to a workspace area. Press ⌘K from anywhere."
        size="lg"
      >
        <CommandBar items={ITEMS} onSelect={() => setOpen(false)} />
      </Modal>
    </>
  );
}
