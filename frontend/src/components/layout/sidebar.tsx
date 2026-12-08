"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Building2,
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
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Settings,
  Sparkles,
  UserRound,
  X,
} from "lucide-react";

import { api, getCachedAnalysisEntries } from "@/lib/api";
import type { MeResponse, RecentAnalysisEntry } from "@/lib/types";
import { setWorkspaceId } from "@/lib/workspace";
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
    label: "WORKSPACE",
    items: [
      { href: "/", label: "Home", icon: Home, exact: true },
      { href: "/datasets", label: "Data", icon: Database },
      { href: "/explore", label: "Explore", icon: Compass },
      { href: "/dashboard", label: "Dashboards", icon: LayoutGrid },
      { href: "/reports", label: "Reports", icon: FileText },
      { href: "/reviews", label: "Reviews", icon: ClipboardCheck },
      { href: "/models", label: "Models", icon: Network },
    ],
  },
  {
    label: "DATA ENGINEERING",
    items: [
      { href: "/sources", label: "Sources", icon: Database },
      { href: "/pipelines", label: "Pipelines", icon: GitBranch },
      { href: "/runs", label: "Runs", icon: History },
    ],
  },
  {
    label: "INTELLIGENCE",
    items: [
      { href: "/ask", label: "Ask Souly", icon: Sparkles },
      { href: "/insights", label: "Insights", icon: Lightbulb },
    ],
  },
  {
    label: "ACCOUNT",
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
  const [me, setMe] = useState<MeResponse | null>(null);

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

  useEffect(() => {
    let alive = true;
    api
      .getMe()
      .then((response) => {
        if (alive) setMe(response);
      })
      .catch(() => {
        // The shell stays usable; backend authorization still fails closed.
      });
    return () => {
      alive = false;
    };
  }, []);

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
        <Link href="/explore" onClick={onNavigate} className="block" aria-label="New exploration">
          <Button
            className={cn(
              "w-full",
              collapsed ? "size-9 justify-center px-0" : "justify-start",
            )}
          >
            <Plus aria-hidden />
            {!collapsed ? <span>New exploration</span> : null}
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

      <div className={cn("border-t border-border p-2", collapsed && "flex flex-col items-center gap-1")}>
        {!collapsed ? (
          <label className="mb-1 block px-1">
            <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-subtle-foreground">
              Workspace
            </span>
            <select
              value={me?.current_workspace_id ?? ""}
              onChange={(event) => {
                if (!event.target.value) return;
                setWorkspaceId(event.target.value);
                window.location.reload();
              }}
              aria-label="Switch workspace"
              className="mt-1 h-8 w-full rounded-control border border-border bg-surface px-2 text-xs text-foreground outline-none focus:border-border-strong"
            >
              {(me?.workspaces ?? []).length === 0 ? (
                <option value="">Souly workspace</option>
              ) : (
                me?.workspaces.map((workspace) => (
                  <option key={workspace.id} value={workspace.id}>
                    {workspace.name}
                  </option>
                ))
              )}
            </select>
          </label>
        ) : (
          <Tooltip label="Workspace settings">
            <Link
              href="/settings"
              onClick={onNavigate}
              aria-label="Workspace settings"
              className="flex size-8 items-center justify-center rounded-control text-subtle-foreground hover:bg-surface/70 hover:text-foreground"
            >
              <Building2 className="size-4" aria-hidden />
            </Link>
          </Tooltip>
        )}
        <div className={cn("flex items-center", collapsed ? "flex-col gap-1" : "gap-0.5")}>
          <Tooltip label="Settings">
            <Link
              href="/settings"
              onClick={onNavigate}
              aria-label="Settings"
              className="flex size-8 items-center justify-center rounded-control text-subtle-foreground hover:bg-surface/70 hover:text-foreground"
            >
              <Settings className="size-4" aria-hidden />
            </Link>
          </Tooltip>
          <Tooltip label={me?.display_name || me?.email || "User profile"}>
            <Link
              href="/settings"
              onClick={onNavigate}
              aria-label="User profile"
              className="flex size-8 items-center justify-center rounded-full bg-accent-muted text-accent-muted-foreground"
            >
              <UserRound className="size-3.5" aria-hidden />
            </Link>
          </Tooltip>
          {onToggle ? (
            <button
              type="button"
              onClick={onToggle}
              className={cn(
                "flex h-8 items-center gap-2 rounded-control text-xs text-subtle-foreground transition-colors hover:bg-surface/70 hover:text-foreground",
                collapsed ? "w-8 justify-center" : "ml-auto px-2",
              )}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            >
              {collapsed ? (
                <PanelLeftOpen className="size-4" aria-hidden />
              ) : (
                <>
                  <PanelLeftClose className="size-4" aria-hidden />
                  <span>Collapse</span>
                </>
              )}
            </button>
          ) : null}
        </div>
      </div>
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
  const panelRef = useRef<HTMLDivElement>(null);
  const restoreFocusRef = useRef<HTMLElement | null>(null);

  const close = useCallback(() => {
    // Move focus out before the parent marks this subtree inert. Without this,
    // a close-button/Escape close leaves focus inside a hidden container.
    if (
      restoreFocusRef.current &&
      panelRef.current?.contains(document.activeElement)
    ) {
      restoreFocusRef.current.focus();
    }
    onClose();
  }, [onClose]);

  const handleKeyDown = useCallback(
    (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    },
    [close],
  );

  useEffect(() => {
    if (!open) return;
    const panel = panelRef.current;
    restoreFocusRef.current = document.activeElement as HTMLElement | null;
    document.addEventListener("keydown", handleKeyDown);
    document.body.style.overflow = "hidden";
    const timer = window.setTimeout(() => {
      panel?.querySelector<HTMLElement>("button, a[href], input, select")?.focus();
    }, 0);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = "";
      window.clearTimeout(timer);
      // The explicit close path normally restores focus first. This covers a
      // parent-driven close or a route change while focus is still inside.
      if (
        restoreFocusRef.current &&
        panel?.contains(document.activeElement)
      ) {
        restoreFocusRef.current.focus();
      }
    };
  }, [open, handleKeyDown]);

  return (
    <div
      className={cn("fixed inset-0 z-50 lg:hidden", !open && "pointer-events-none")}
      inert={!open}
    >
      <div
        className={cn(
          "absolute inset-0 bg-foreground/25 transition-opacity duration-[var(--duration-standard)]",
          open ? "opacity-100" : "opacity-0",
        )}
        onClick={close}
        aria-hidden
      />
      <div
        ref={panelRef}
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
            onClick={close}
            aria-label="Close navigation"
          >
            <X aria-hidden />
          </Button>
        </div>
        <SidebarContent onNavigate={close} />
      </div>
    </div>
  );
}
