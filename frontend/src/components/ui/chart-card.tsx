import * as React from "react";

import { cn } from "@/lib/utils";
import { Card } from "./card";

export function ChartCard({
  title,
  description,
  action,
  children,
  footer,
  className,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
  className?: string;
}) {
  return (
    <Card className={cn("flex min-w-0 flex-col", className)}>
      <div className="flex items-start justify-between gap-4 px-5 pb-4 pt-5">
        <div className="min-w-0">
          <h2 className="text-card font-semibold tracking-[-0.01em] text-foreground">
            {title}
          </h2>
          {description ? (
            <p className="mt-1 text-xs leading-5 text-muted-foreground">
              {description}
            </p>
          ) : null}
        </div>
        {action ? <div className="shrink-0">{action}</div> : null}
      </div>
      <div className="min-w-0 flex-1 px-5">{children}</div>
      {footer ? (
        <div className="mt-4 border-t border-border px-5 py-3 text-xs text-subtle-foreground">
          {footer}
        </div>
      ) : null}
    </Card>
  );
}
