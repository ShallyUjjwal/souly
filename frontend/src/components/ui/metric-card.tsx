import * as React from "react";
import { ArrowUpRight } from "lucide-react";

import { cn } from "@/lib/utils";
import { Card } from "./card";

export function MetricCard({
  label,
  value,
  detail,
  icon,
  href,
  className,
}: {
  label: string;
  value: React.ReactNode;
  detail?: React.ReactNode;
  icon?: React.ReactNode;
  href?: string;
  className?: string;
}) {
  const content = (
    <>
      <div className="flex items-start justify-between gap-3">
        <span className="text-xs font-medium text-muted-foreground">{label}</span>
        <span className="flex size-7 items-center justify-center rounded-md bg-surface-muted text-subtle-foreground [&_svg]:size-3.5">
          {icon}
        </span>
      </div>
      <div className="mt-4 flex items-baseline justify-between gap-2">
        <span className="text-[28px] font-semibold leading-none tracking-[-0.04em] tabular-nums text-foreground">
          {value}
        </span>
        {href ? (
          <ArrowUpRight
            className="size-3.5 text-subtle-foreground transition-colors group-hover:text-foreground"
            aria-hidden
          />
        ) : null}
      </div>
      {detail ? (
        <p className="mt-2 text-xs leading-5 text-muted-foreground">{detail}</p>
      ) : null}
    </>
  );

  return (
    <Card
      className={cn(
        "group p-5 transition-colors hover:border-border-strong",
        className,
      )}
    >
      {href ? (
        <a href={href} className="block rounded-panel focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring">
          {content}
        </a>
      ) : (
        content
      )}
    </Card>
  );
}
