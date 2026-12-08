"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  Bell,
  Building2,
  ChevronDown,
  Database,
  Menu,
  TriangleAlert,
} from "lucide-react";

import { api } from "@/lib/api";
import type { Dataset, MeResponse } from "@/lib/types";
import { setWorkspaceId } from "@/lib/workspace";
import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/components/theme/theme-toggle";
import { CommandMenu } from "./command-menu";
import { UserMenu } from "./user-menu";

const SECTION_LABELS: Record<string, string> = {
  datasets: "Data",
  explore: "Explore",
  dashboard: "Dashboards",
  reports: "Reports",
  models: "Models",
  sources: "Sources",
  pipelines: "Pipelines",
  runs: "Runs",
  ask: "Ask Souly",
  insights: "Insights",
  settings: "Settings",
  analyst: "AI Analyst",
  analysis: "Analysis",
  conversations: "Conversations",
};

function Breadcrumb({ datasetName }: { datasetName?: string }) {
  const pathname = usePathname();
  const parts = pathname.split("/").filter(Boolean);
  if (parts.length === 0) return <span className="text-xs text-subtle-foreground">Overview</span>;
  const section = SECTION_LABELS[parts[0]] ?? parts[0];
  const detail = parts.length > 1 ? (datasetName ?? "Details") : null;
  return (
    <nav aria-label="Breadcrumb" className="hidden min-w-0 items-center gap-1.5 text-xs lg:flex">
      <Link href="/" className="text-subtle-foreground transition-colors hover:text-foreground">
        Home
      </Link>
      <span className="text-subtle-foreground/60" aria-hidden>/</span>
      <span className={detail ? "text-subtle-foreground" : "text-foreground"}>{section}</span>
      {detail ? (
        <>
          <span className="text-subtle-foreground/60" aria-hidden>/</span>
          <span className="max-w-44 truncate text-foreground">{detail}</span>
        </>
      ) : null}
    </nav>
  );
}

function DatasetContextSelect({ datasets }: { datasets: Dataset[] }) {
  const pathname = usePathname();
  const router = useRouter();
  const searchParams = useSearchParams();
  const routeId = pathname.match(/^\/datasets\/([0-9a-f-]{36})/i)?.[1];
  const exploreId = pathname.startsWith("/explore") ? searchParams.get("dataset") : null;
  const selected = routeId ?? exploreId ?? "";

  return (
    <label className="relative hidden items-center xl:flex">
      <Database className="pointer-events-none absolute left-2 size-3.5 text-subtle-foreground" aria-hidden />
      <span className="sr-only">Selected dataset</span>
      <select
        value={selected}
        onChange={(event) => {
          const id = event.target.value;
          if (pathname.startsWith("/explore")) {
            router.push(id ? `/explore?dataset=${encodeURIComponent(id)}` : "/explore");
          } else {
            router.push(id ? `/datasets/${id}` : "/datasets");
          }
        }}
        aria-label="Selected dataset"
        className="h-8 max-w-48 appearance-none rounded-control border border-border bg-surface py-1 pl-7 pr-6 text-xs text-muted-foreground outline-none hover:border-border-strong"
      >
        <option value="">All data</option>
        {datasets.map((dataset) => (
          <option key={dataset.id} value={dataset.id}>
            {dataset.name}
          </option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute right-1.5 size-3 text-subtle-foreground" aria-hidden />
    </label>
  );
}

export function TopBar({ onMenuClick }: { onMenuClick: () => void }) {
  const pathname = usePathname();
  const [me, setMe] = React.useState<MeResponse | null>(null);
  const [datasets, setDatasets] = React.useState<Dataset[]>([]);

  React.useEffect(() => {
    let alive = true;
    void Promise.all([
      api.getMe().catch(() => null),
      api.listDatasets().catch(() => []),
    ]).then(([identity, data]) => {
      if (!alive) return;
      setMe(identity);
      setDatasets(data);
    });
    return () => {
      alive = false;
    };
  }, []);

  const currentWorkspace = me?.workspaces.find((w) => w.id === me.current_workspace_id);
  const datasetMatch = pathname.match(/^\/datasets\/([0-9a-f-]{36})/i);
  const selectedDatasetId = datasetMatch?.[1] ?? "";
  const datasetName = datasets.find((dataset) => dataset.id === selectedDatasetId)?.name;
  const failed = datasets.filter((dataset) => dataset.status === "failed").length;
  const processing = datasets.filter((dataset) => dataset.status === "processing").length;
  const alerts = failed + processing;

  return (
    <header className="flex h-14 shrink-0 items-center gap-2 border-b border-border bg-surface px-3 sm:px-4">
      <Button
        variant="ghost"
        size="icon"
        className="lg:hidden"
        onClick={onMenuClick}
        aria-label="Open navigation"
      >
        <Menu aria-hidden />
      </Button>

      <Link
        href="/"
        className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-accent text-[12px] font-bold text-accent-foreground lg:hidden"
        aria-label="Souly home"
      >
        S
      </Link>

      <div className="flex min-w-0 items-center gap-2">
        <Building2 className="hidden size-3.5 text-subtle-foreground sm:block" aria-hidden />
        <label className="relative flex min-w-0 items-center">
          <span className="sr-only">Current workspace</span>
          <select
            value={me?.current_workspace_id ?? ""}
            onChange={(event) => {
              if (!event.target.value) return;
              setWorkspaceId(event.target.value);
              window.location.reload();
            }}
            aria-label="Current workspace"
            className="h-8 max-w-36 appearance-none rounded-control bg-transparent py-1 pl-0 pr-5 text-[13px] font-medium text-foreground outline-none hover:bg-surface-muted sm:max-w-48"
          >
            {(me?.workspaces ?? []).length === 0 ? (
              <option value="">{currentWorkspace?.name ?? "Souly workspace"}</option>
            ) : (
              me?.workspaces.map((workspace) => (
                <option key={workspace.id} value={workspace.id}>
                  {workspace.name}
                </option>
              ))
            )}
          </select>
          <ChevronDown className="pointer-events-none absolute right-1 size-3 text-subtle-foreground" aria-hidden />
        </label>
        <span className="mx-1 hidden h-4 w-px bg-border lg:block" aria-hidden />
        <Breadcrumb datasetName={datasetName} />
      </div>

      <div className="ml-auto flex items-center gap-1.5">
        <React.Suspense
          fallback={
            <span className="hidden h-8 w-32 items-center rounded-control border border-border px-2 text-[11px] text-subtle-foreground xl:flex">
              Dataset
            </span>
          }
        >
          <DatasetContextSelect datasets={datasets} />
        </React.Suspense>
        <CommandMenu />
        <details className="relative">
          <summary
            className="relative flex size-8 cursor-pointer list-none items-center justify-center rounded-control text-muted-foreground transition-colors hover:bg-surface-muted hover:text-foreground [&::-webkit-details-marker]:hidden"
            aria-label={alerts ? `${alerts} pipeline alerts` : "Notifications"}
          >
            <Bell className="size-4" aria-hidden />
            {alerts > 0 ? (
              <span className="absolute right-1 top-1 flex size-3.5 items-center justify-center rounded-full bg-warning text-[8px] font-bold text-white">
                {alerts > 9 ? "9+" : alerts}
              </span>
            ) : null}
          </summary>
          <div className="absolute right-0 z-50 mt-2 w-72 rounded-panel border border-border bg-surface p-2 shadow-menu">
            <div className="flex items-center justify-between px-2 py-1.5">
              <p className="text-xs font-semibold text-foreground">Pipeline activity</p>
              <Link href="/runs" className="text-[11px] text-accent hover:underline">
                View runs
              </Link>
            </div>
            {failed === 0 && processing === 0 ? (
              <p className="px-2 py-3 text-xs text-muted-foreground">No active or failed ingestion runs.</p>
            ) : (
              <ul className="space-y-1">
                {failed > 0 ? (
                  <li className="flex items-center gap-2 rounded-control bg-warning-muted/60 px-2 py-2 text-xs text-warning">
                    <TriangleAlert className="size-3.5" aria-hidden />
                    {failed} dataset{failed === 1 ? "" : "s"} failed ingestion
                  </li>
                ) : null}
                {processing > 0 ? (
                  <li className="flex items-center gap-2 rounded-control bg-info-muted/60 px-2 py-2 text-xs text-info">
                    <span className="size-2 animate-pulse rounded-full bg-info" aria-hidden />
                    {processing} dataset{processing === 1 ? "" : "s"} processing
                  </li>
                ) : null}
              </ul>
            )}
          </div>
        </details>
        <span className="mx-0.5 hidden h-4 w-px bg-border sm:block" aria-hidden />
        <ThemeToggle />
        <UserMenu />
      </div>
    </header>
  );
}
