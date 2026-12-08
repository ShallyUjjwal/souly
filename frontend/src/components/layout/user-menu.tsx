"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronDown, LogOut, Settings } from "lucide-react";

import { api } from "@/lib/api";
import { clearWorkspaceId, setWorkspaceId } from "@/lib/workspace";
import { authClient } from "@/lib/auth-client";
import type { MeResponse } from "@/lib/types";
import { buttonVariants } from "@/components/ui/button";
import { Select } from "@/components/ui/select";

function initials(name: string | null | undefined, email: string | null | undefined): string {
  const source = name?.trim() || email?.split("@")[0] || "S";
  const parts = source.split(/[\s._-]+/).filter(Boolean);
  return (parts.length > 1 ? `${parts[0][0]}${parts[1][0]}` : source.slice(0, 2)).toUpperCase();
}

export function UserMenu() {
  const router = useRouter();
  const [me, setMe] = React.useState<MeResponse | null>(null);
  const [open, setOpen] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const rootRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    let alive = true;
    api
      .getMe()
      .then((response) => {
        if (alive) setMe(response);
      })
      .catch(() => {
        if (alive) setMe({ authenticated: false, workspaces: [] });
      });
    return () => {
      alive = false;
    };
  }, []);

  React.useEffect(() => {
    function onClick(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  async function handleLogout() {
    setBusy(true);
    try {
      // Revokes the session family server-side and clears the HttpOnly cookies.
      await authClient.logout();
    } catch {
      // A session may already be gone; still clear the workspace choice.
    }
    clearWorkspaceId();
    setBusy(false);
    router.replace("/login");
    router.refresh();
  }

  if (!me) {
    return (
      <div
        className="size-8 animate-pulse rounded-full bg-surface-muted"
        aria-label="Loading account"
      />
    );
  }

  if (!me.authenticated) {
    return (
      <Link
        href="/login"
        className={buttonVariants({ variant: "outline", size: "sm" })}
      >
        Sign in
      </Link>
    );
  }

  const current = me.workspaces.find(
    (workspace) => workspace.id === me.current_workspace_id,
  );

  return (
    <div className="relative" ref={rootRef}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="flex h-8 items-center gap-2 rounded-control px-1.5 text-sm transition-colors hover:bg-surface-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        aria-haspopup="menu"
        aria-expanded={open}
      >
        <span className="flex size-7 items-center justify-center rounded-full bg-accent-muted text-[10px] font-semibold text-accent-muted-foreground">
          {initials(me.display_name, me.email)}
        </span>
        <span className="hidden max-w-32 truncate text-xs text-muted-foreground sm:inline">
          {current?.name ?? "Workspace"}
        </span>
        <ChevronDown className="size-3.5 text-subtle-foreground" aria-hidden />
      </button>

      {open ? (
        <div
          role="menu"
          className="absolute right-0 z-50 mt-2 w-72 rounded-panel border border-border bg-surface p-2 shadow-menu"
        >
          <div className="border-b border-border px-2.5 pb-3 pt-1.5">
            <p className="truncate text-[13px] font-medium">{me.display_name || me.email}</p>
            <p className="truncate text-xs text-muted-foreground">{me.email}</p>
          </div>

          {me.workspaces.length > 0 ? (
            <label className="mt-2 block px-1">
              <span className="text-[10px] font-medium uppercase tracking-[0.12em] text-subtle-foreground">
                Workspace
              </span>
              <Select
                wrapperClassName="mt-1"
                value={me.current_workspace_id ?? ""}
                onChange={(event) => {
                  setWorkspaceId(event.target.value);
                  setOpen(false);
                  router.refresh();
                  window.location.reload();
                }}
                aria-label="Switch workspace"
              >
                {me.workspaces.map((workspace) => (
                  <option key={workspace.id} value={workspace.id}>
                    {workspace.name} · {workspace.role}
                  </option>
                ))}
              </Select>
            </label>
          ) : null}

          <div className="mt-2 border-t border-border pt-1">
            <Link
              href="/settings"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2 rounded-control px-2.5 py-2 text-[13px] text-muted-foreground hover:bg-surface-muted hover:text-foreground"
            >
              <Settings className="size-4" aria-hidden />
              Account settings
            </Link>
            <button
              type="button"
              role="menuitem"
              onClick={handleLogout}
              disabled={busy}
              className="flex w-full items-center gap-2 rounded-control px-2.5 py-2 text-left text-[13px] text-muted-foreground hover:bg-surface-muted hover:text-foreground disabled:opacity-50"
            >
              <LogOut className="size-4" aria-hidden />
              {busy ? "Signing out…" : "Sign out"}
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
