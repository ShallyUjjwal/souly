"use client";

import Link from "next/link";
import { Menu } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ThemeToggle } from "@/components/theme/theme-toggle";
import { CommandMenu } from "./command-menu";
import { UserMenu } from "./user-menu";

export function TopBar({ onMenuClick }: { onMenuClick: () => void }) {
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
        className="flex items-center gap-2 lg:hidden"
        aria-label="Souly home"
      >
        <span className="flex size-7 items-center justify-center rounded-lg bg-accent text-[13px] font-bold text-accent-foreground">
          S
        </span>
        <span className="text-[15px] font-semibold tracking-[-0.03em]">Souly</span>
      </Link>

      <div className="ml-auto flex items-center gap-2">
        <CommandMenu />
        <span className="mx-0.5 hidden h-4 w-px bg-border sm:block" aria-hidden />
        <ThemeToggle />
        <UserMenu />
      </div>
    </header>
  );
}
