import type { Metadata } from "next";
import Link from "next/link";
import { Database, FileText, ShieldCheck, Sparkles } from "lucide-react";

import { Alert } from "@/components/ui/feedback";
import { Card } from "@/components/ui/card";
import { PageHeader, SectionHeader } from "@/components/ui/page-header";
import { StatusBadge } from "@/components/ui/status-badge";

export const metadata: Metadata = { title: "Help" };

const STEPS = [
  {
    title: "1 · Attach a dataset",
    body: "Upload a CSV or Excel file. Souly profiles the columns, types and quality before anything is analyzed.",
    icon: Database,
  },
  {
    title: "2 · Ask a question",
    body: "Souly proposes the interpretation and the SQL. Nothing is executed until the backend validates the plan.",
    icon: Sparkles,
  },
  {
    title: "3 · Inspect the evidence",
    body: "Every result carries its validated SQL, execution metadata and limitations. AI suggestions stay visibly separate from verified facts.",
    icon: ShieldCheck,
  },
  {
    title: "4 · Decide and preserve",
    body: "You decide what to trust, add verified analyses to reports, and keep the trail intact for the next reader.",
    icon: FileText,
  },
];

export default function HelpPage() {
  return (
    <div className="mx-auto w-full max-w-[1000px] px-4 py-8 sm:px-6 lg:px-8">
      <PageHeader
        eyebrow="Help"
        title="How Souly reaches an answer"
        description="Souly is built around a simple contract: the AI proposes, the backend verifies, and you make the final call. This page explains what that means in the interface."
      />

      <div className="mt-8 grid gap-3 sm:grid-cols-2">
        {STEPS.map((step) => {
          const Icon = step.icon;
          return (
            <Card key={step.title} className="p-5">
              <span className="flex size-8 items-center justify-center rounded-lg bg-surface-muted text-subtle-foreground">
                <Icon className="size-4" aria-hidden />
              </span>
              <h2 className="mt-4 text-card font-semibold text-foreground">{step.title}</h2>
              <p className="mt-1.5 text-[13px] leading-6 text-muted-foreground">{step.body}</p>
            </Card>
          );
        })}
      </div>

      <section className="mt-10">
        <SectionHeader
          title="Reading the interface"
          description="Labels are intentional. They tell you where a claim came from."
        />
        <Card className="mt-4 divide-y divide-border">
          <div className="flex flex-col gap-2 p-5 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <p className="text-[13px] font-medium">Suggestion</p>
              <p className="mt-1 max-w-xl text-xs leading-5 text-muted-foreground">
                AI-generated guidance that has not become a verified result. Treat
                it as a proposed next step, not a conclusion.
              </p>
            </div>
            <StatusBadge status="info" label="AI proposes" />
          </div>
          <div className="flex flex-col gap-2 p-5 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <p className="text-[13px] font-medium">Verified</p>
              <p className="mt-1 max-w-xl text-xs leading-5 text-muted-foreground">
                The SQL passed backend validation and executed against the dataset.
                The result still has scope and limitations, which are shown alongside it.
              </p>
            </div>
            <StatusBadge status="verified" />
          </div>
          <div className="flex flex-col gap-2 p-5 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <p className="text-[13px] font-medium">Processing</p>
              <p className="mt-1 max-w-xl text-xs leading-5 text-muted-foreground">
                The backend is still profiling or executing. No result is presented
                until the record reports completion.
              </p>
            </div>
            <StatusBadge status="processing" />
          </div>
        </Card>
      </section>

      <Alert tone="info" className="mt-8" title="A note on confidence">
        Confidence describes how strongly the evidence supports an interpretation.
        It is not a probability that the statement is true, and Souly never renders
        it as one.
      </Alert>

      <p className="mt-8 text-xs leading-5 text-muted-foreground">
        Need to revisit a result? Open{" "}
        <Link href="/conversations" className="font-medium text-accent hover:underline">
          Conversations
        </Link>{" "}
        or start again from{" "}
        <Link href="/datasets" className="font-medium text-accent hover:underline">
          Datasets
        </Link>
        .
      </p>
    </div>
  );
}
