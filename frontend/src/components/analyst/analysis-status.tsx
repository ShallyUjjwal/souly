import { CheckCircle2, CircleDashed, Loader2, AlertTriangle, XCircle, HelpCircle } from "lucide-react";
import type { AnalysisStatus } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";

/*
 * Maps raw backend analysis states to human-readable UI. Raw state strings
 * and internal error codes are never surfaced directly.
 */
const STATUS_UI: Record<
  AnalysisStatus,
  {
    label: string;
    tone: "muted" | "accent" | "success" | "warning" | "destructive";
    icon: React.ComponentType<{ className?: string }>;
    inProgress: boolean;
  }
> = {
  // "pending" is the pre-plan state; "validated"/"executing" are transient
  // steps the synchronous API normally moves through before responding.
  pending: { label: "Queued", tone: "muted", icon: CircleDashed, inProgress: true },
  generated: { label: "Plan ready", tone: "muted", icon: CircleDashed, inProgress: true },
  validated: { label: "Validated", tone: "accent", icon: CheckCircle2, inProgress: true },
  executing: { label: "Running query", tone: "accent", icon: Loader2, inProgress: true },
  completed: { label: "Analysis complete", tone: "success", icon: CheckCircle2, inProgress: false },
  validation_failed: { label: "Validation failed", tone: "destructive", icon: XCircle, inProgress: false },
  execution_failed: { label: "Execution failed", tone: "destructive", icon: XCircle, inProgress: false },
  generation_failed: { label: "Couldn't generate analysis", tone: "destructive", icon: XCircle, inProgress: false },
  needs_clarification: { label: "Needs clarification", tone: "warning", icon: HelpCircle, inProgress: false },
};

export function AnalysisStatusBadge({
  status,
  className,
}: {
  status: AnalysisStatus;
  className?: string;
}) {
  const ui = STATUS_UI[status];
  const Icon = ui.icon;
  return (
    <Badge
      variant={ui.tone === "muted" ? "default" : ui.tone}
      className={cn(ui.inProgress && status === "executing" && "text-accent", className)}
    >
      <Icon className={cn("size-3", status === "executing" && "animate-spin")} aria-hidden />
      {ui.label}
    </Badge>
  );
}

/**
 * In-progress stepper shown while an analysis runs: plan → validate → run.
 * Only rendered for transient states; completed/failed states use badges.
 */
export function AnalysisProgressSteps({ status }: { status: AnalysisStatus }) {
  const steps = [
    { key: "plan", label: "Planning analysis", activeAt: ["pending", "generated"] },
    { key: "validate", label: "Validating SQL", activeAt: ["validated", "validation_failed"] },
    { key: "run", label: "Running query", activeAt: ["executing"] },
  ] as const;

  const currentStep = steps.findIndex((s) => (s.activeAt as readonly string[]).includes(status));

  return (
    <div className="space-y-3" aria-live="polite">
      {steps.map((step, i) => {
        const state =
          currentStep === -1 || i < currentStep ? "done" : i === currentStep ? "active" : "todo";
        return (
          <div key={step.key} className="flex items-center gap-3">
            {state === "active" ? (
              <Loader2 className="size-4 animate-spin text-accent" aria-hidden />
            ) : state === "done" ? (
              <CheckCircle2 className="size-4 text-success" aria-hidden />
            ) : (
              <CircleDashed className="size-4 text-subtle-foreground" aria-hidden />
            )}
            <span
              className={cn(
                "text-sm",
                state === "active" && "font-medium text-foreground",
                state === "done" && "text-muted-foreground",
                state === "todo" && "text-subtle-foreground",
              )}
            >
              {step.label}
            </span>
          </div>
        );
      })}
      {status === "validation_failed" ? (
        <p className="flex items-start gap-2 text-sm text-destructive">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
          The generated query failed safety validation, so it was never run.
        </p>
      ) : null}
    </div>
  );
}
