import * as React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  CircleDot,
  Clock3,
  FileEdit,
  Info,
  Loader2,
  ShieldCheck,
  XCircle,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { Badge } from "./badge";

export type StatusTone =
  | "verified"
  | "ready"
  | "completed"
  | "processing"
  | "pending"
  | "draft"
  | "warning"
  | "failed"
  | "error"
  | "info";

const STATUS: Record<
  StatusTone,
  {
    label: string;
    variant: "success" | "warning" | "destructive" | "accent" | "info" | "default";
    Icon: React.ComponentType<{ className?: string }>;
    spin?: boolean;
  }
> = {
  verified: { label: "Verified", variant: "success", Icon: ShieldCheck },
  ready: { label: "Ready", variant: "success", Icon: CheckCircle2 },
  completed: { label: "Completed", variant: "success", Icon: CheckCircle2 },
  processing: {
    label: "Processing",
    variant: "warning",
    Icon: Loader2,
    spin: true,
  },
  pending: { label: "Pending", variant: "warning", Icon: Clock3 },
  draft: { label: "Draft", variant: "default", Icon: FileEdit },
  warning: { label: "Needs attention", variant: "warning", Icon: AlertTriangle },
  failed: { label: "Failed", variant: "destructive", Icon: XCircle },
  error: { label: "Error", variant: "destructive", Icon: XCircle },
  info: { label: "Information", variant: "info", Icon: Info },
};

export function StatusBadge({
  status,
  label,
  className,
}: {
  status: StatusTone;
  label?: string;
  className?: string;
}) {
  const ui = STATUS[status];
  const Icon = ui.Icon;
  return (
    <Badge variant={ui.variant} className={cn("gap-1", className)}>
      <Icon
        className={cn("size-3", ui.spin && "animate-spin")}
        aria-hidden
      />
      {label ?? ui.label}
    </Badge>
  );
}

/** A quiet, non-decorative dot for verified/attention labels. */
export function StatusDot({
  tone = "neutral",
  className,
}: {
  tone?: "neutral" | "success" | "warning" | "danger" | "accent";
  className?: string;
}) {
  const color = {
    neutral: "bg-subtle-foreground",
    success: "bg-success",
    warning: "bg-warning",
    danger: "bg-destructive",
    accent: "bg-accent",
  }[tone];
  return (
    <span
      className={cn("inline-block size-1.5 shrink-0 rounded-full", color, className)}
      aria-hidden
    />
  );
}

export { CircleDot };
