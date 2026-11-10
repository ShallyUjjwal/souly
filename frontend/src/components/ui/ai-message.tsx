import * as React from "react";
import { Sparkles } from "lucide-react";

import { cn } from "@/lib/utils";
import { StatusBadge } from "./status-badge";

export function AIMessage({
  children,
  role = "assistant",
  verified = false,
  title = "Souly",
  className,
}: {
  children: React.ReactNode;
  role?: "assistant" | "user";
  verified?: boolean;
  title?: string;
  className?: string;
}) {
  if (role === "user") {
    return (
      <div className={cn("ml-auto max-w-2xl rounded-panel border border-border bg-surface-muted px-4 py-3", className)}>
        <p className="text-xs font-medium text-muted-foreground">You</p>
        <div className="mt-1 text-sm leading-6 text-foreground">{children}</div>
      </div>
    );
  }

  return (
    <div
      className={cn(
        "max-w-3xl rounded-panel border border-accent/20 bg-accent-muted/45 px-4 py-3",
        className,
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex size-5 items-center justify-center rounded-md bg-accent text-accent-foreground">
          <Sparkles className="size-3" aria-hidden />
        </span>
        <span className="text-xs font-medium text-foreground">{title}</span>
        <StatusBadge
          status={verified ? "verified" : "info"}
          label={verified ? "Verified evidence" : "Suggestion"}
          className="ml-auto"
        />
      </div>
      <div className="mt-2 text-sm leading-6 text-foreground">{children}</div>
    </div>
  );
}
