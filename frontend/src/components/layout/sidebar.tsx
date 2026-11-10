"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  Database,
  FileText,
  HelpCircle,
  Home,
  LayoutGrid,
  MessageSquareText,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  SearchCheck,
  Settings,
  X,
} from "lucide-react";

import { api, getCachedAnalysisEntries } from "@/lib/api";
import type { RecentAnalysisEntry } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/tooltip";

type NavItem = {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
  exact?: boolean;
};

const NAV_GROUPS: { label: string; items: NavItem[] }[] = [
  {
    label: "Workspace",
    items: [
      { href: "/", label: "Home", icon: Home, exact: true },
      { href: "/analyst", label: "AI Analyst", icon: SearchCheck },
      { href: "/datasets", label: "Datasets", icon: Database },
      { href: "/reports", label: "Reports", icon: FileText },
      { href: "/dashboard", label: "Dashboards", icon: LayoutGrid },
      { href: "/models", label: "Data models", icon: Network },
      { href: "/conversations", label: "Conversations", icon: MessageSquareText },
    ],
  },
  {
    label: "Account",
    items: [
      { href: "/settings", label: "Settings", icon: Settings },
      { href: "/help", label: "Help", icon: HelpCircle },
    ],
  },
];

function isActive(pathname: string, item: NavItem): boolean {
  if (item.exact) return pathname === item.href;
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

export function SidebarContent({
  onNavigate,
  collapsed = false,
  onToggle,
}: {
  onNavigate?: () => void;
  collapsed?: boolean;
  onToggle?: () => void;
}) {
  const pathname = usePathname();
  const [recent, setRecent] = useState<RecentAnalysisEntry[]>([]);

  useEffect(() => {
    let alive = true;
    setRecent(
      getCachedAnalysisEntries()
        .slice(-4)
        .reverse()
        .map((analysis) => ({ ...analysis, created_at: "" })),
    );
    api
      .listRecentAnalyses(4)
      .then((entries) => {
        if (alive) setRecent(entries);
      })
      .catch(() => {
        // Keep the session cache when the backend is unavailable.
      });
    return () => {
      alive = false;
    };
  }, [pathname]);

  const linkClass = (active: boolean) =>
    cn(
      "group flex h-8 items-center gap-2.5 rounded-control px-2.5 text-[13px] font-medium text-muted-foreground transition-colors hover:bg-surface/70 hover:text-foreground",
      active && "bg-surface text-foreground shadow-xs",
      collapsed && "justify-center px-0",
    );

  return (
    <div className="flex h-full flex-col bg-sidebar">
      <div
        className={cn(
          "flex h-14 shrink-0 items-center",
          collapsed ? "justify-center px-2" : "justify-between px-4",
        )}
      >
        <Link
          href="/"
          className="flex items-center gap-2.5 rounded-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          onClick={onNavigate}
          aria-label="Souly home"
        >
          <span className="flex size-7 items-center justify-center rounded-lg bg-accent text-[13px] font-bold text-accent-foreground">
            S
          </span>
          {!collapsed ? (
            <span className="text-[15px] font-semibold tracking-[-0.03em] text-foreground">
              Souly
            </span>
          ) : null}
        </Link>
        {!collapsed ? (
          <span className="rounded-full border border-border bg-surface/60 px-1.5 py-0.5 text-[10px] font-medium text-subtle-foreground">
            BI
          </span>
        ) : null}
      </div>

      <div className={cn("pb-2", collapsed ? "px-2" : "px-3")}>
        <Link href="/" onClick={onNavigate} className="block" aria-label="New analysis">
          <Button
            className={cn(
              "w-full",
              collapsed ? "size-9 justify-center px-0" : "justify-start",
            )}
          >
            <Plus aria-hidden />
            {!collapsed ? <span>New analysis</span> : null}
          </Button>
        </Link>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 pb-4" aria-label="Main">
        {NAV_GROUPS.map((group, groupIndex) => (
          <div key={group.label} className={cn(groupIndex > 0 && "mt-6")}>
            {!collapsed ? (
              <h2 className="mb-1.5 px-2.5 text-[10px] font-medium uppercase tracking-[0.12em] text-subtle-foreground">
                {group.label}
              </h2>
            ) : groupIndex > 0 ? (
              <div className="mx-auto mb-2 h-px w-6 bg-border" aria-hidden />
            ) : null}
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const active = isActive(pathname, item);
                const Icon = item.icon;
                const link = (
                  <Link
                    href={item.href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={linkClass(active)}
                  >
                    <Icon className="size-4 shrink-0" aria-hidden />
                    {!collapsed ? <span>{item.label}</span> : null}
                  </Link>
                );
                return (
                  <li key={item.href}>
                    {collapsed ? <Tooltip label={item.label}>{link}</Tooltip> : link}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}

        {!collapsed && recent.length > 0 ? (
          <div className="mt-7">
            <h2 className="mb-1.5 px-2.5 text-[10px] font-medium uppercase tracking-[0.12em] text-subtle-foreground">
              Recent
            </h2>
            <ul className="space-y-0.5">
              {recent.map((analysis) => (
                <li key={analysis.analysis_id}>
                  <Link
                    href={`/analysis/${analysis.analysis_id}`}
                    onClick={onNavigate}
                    className={cn(
                      "block truncate rounded-control px-2.5 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-surface/70 hover:text-foreground",
                      pathname === `/analysis/${analysis.analysis_id}` &&
                        "bg-surface/70 text-foreground",
                    )}
                  >
                    {analysis.question}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </nav>

      {onToggle ? (
        <div className={cn("border-t border-border p-2", collapsed && "flex justify-center")}>
          <button
            type="button"
            onClick={onToggle}
            className={cn(
              "flex h-8 items-center gap-2 rounded-control text-xs text-subtle-foreground transition-colors hover:bg-surface/70 hover:text-foreground",
              collapsed ? "w-9 justify-center" : "w-full px-2.5",
            )}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? (
              <PanelLeftOpen className="size-4" aria-hidden />
            ) : (
              <>
                <PanelLeftClose className="size-4" aria-hidden />
                <span className="flex-1 text-left">Collapse</span>
              </>
            )}
          </button>
        </div>
      ) : null}
    </div>
  );
}

/** Desktop sidebar. Width is controlled by the shell. */
export function Sidebar({
  collapsed,
  onToggle,
}: {
  collapsed: boolean;
  onToggle: () => void;
}) {
  return (
    <aside
      className={cn(
        "sticky top-0 hidden h-dvh shrink-0 overflow-hidden border-r border-border transition-[width] duration-[var(--duration-standard)] lg:block",
        collapsed ? "w-[68px]" : "w-[248px]",
      )}
      aria-label="Sidebar"
    >
      <SidebarContent collapsed={collapsed} onToggle={onToggle} />
    </aside>
  );
}

/** Mobile slide-over sidebar. */
export function MobileSidebar({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const handleKeyDown = useCallback(
    (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    },
    [onClose],
  );

  useEffect(() => {
    if (!open) return;
    document.addEventListener("keydown", handleKeyDown);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = "";
    };
  }, [open, handleKeyDown]);

  return (
    <div
      className={cn("fixed inset-0 z-50 lg:hidden", !open && "pointer-events-none")}
      aria-hidden={!open}
    >
      <div
        className={cn(
          "absolute inset-0 bg-foreground/25 transition-opacity duration-[var(--duration-standard)]",
          open ? "opacity-100" : "opacity-0",
        )}
        onClick={onClose}
        aria-hidden
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Navigation"
        className={cn(
          "absolute inset-y-0 left-0 w-[264px] shadow-dialog transition-transform duration-[var(--duration-standard)]",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="absolute right-2 top-3 z-10">
          <Button
            variant="ghost"
            size="icon"
            onClick={onClose}
            aria-label="Close navigation"
          >
            <X aria-hidden />
          </Button>
        </div>
        <SidebarContent onNavigate={onClose} />
      </div>
    </div>
  );
}
