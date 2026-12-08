"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, Database, SearchCheck, ShieldCheck, Sparkles } from "lucide-react";

import { api, ApiError } from "@/lib/api";
import type { Dataset } from "@/lib/types";
import { AskSouly } from "@/components/dashboard/ask-souly";
import { PageHeader } from "@/components/ui/page-header";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState } from "@/components/ui/feedback";
import { Skeleton } from "@/components/ui/skeleton";

export default function AskPage() {
  const [datasets, setDatasets] = React.useState<Dataset[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let alive = true;
    api
      .listDatasets()
      .then((list) => alive && setDatasets(list))
      .catch((caught) => {
        if (alive) setError(caught instanceof ApiError ? caught.friendlyMessage : "Datasets could not be loaded.");
      });
    return () => {
      alive = false;
    };
  }, []);

  return (
    <div className="mx-auto w-full max-w-4xl px-5 py-8 sm:px-6 lg:px-10 lg:py-10">
      <PageHeader
        eyebrow="Intelligence"
        title="Ask Souly"
        description="Ask a business question in plain language. AI proposes the analysis; the backend validates and executes the SQL before anything is shown."
        actions={
          <Link href="/analyst">
            <Button variant="outline"><SearchCheck className="size-3.5" aria-hidden /> Open AI Analyst <ArrowRight className="size-3.5" aria-hidden /></Button>
          </Link>
        }
      />

      <div className="mt-7">
        {error ? (
          <ErrorState description={error} />
        ) : datasets === null ? (
          <Skeleton className="h-64 w-full rounded-panel" />
        ) : datasets.filter((dataset) => dataset.status === "ready").length === 0 ? (
          <EmptyState
            icon={<Database aria-hidden />}
            title="No ready datasets"
            description="Upload and review a dataset before asking a question."
            action={<Link href="/datasets"><Button>Go to Data</Button></Link>}
          />
        ) : (
          <AskSouly datasets={datasets} />
        )}
      </div>

      <div className="mt-5 grid gap-3 sm:grid-cols-2">
        <Card className="p-5">
          <div className="flex items-center gap-2">
            <Sparkles className="size-4 text-accent" aria-hidden />
            <h2 className="text-card font-semibold">AI proposes</h2>
          </div>
          <p className="mt-2 text-xs leading-5 text-muted-foreground">
            Souly translates your question into a bounded analysis plan. It never receives unrestricted database access, and AI suggestions remain advisory.
          </p>
        </Card>
        <Card className="p-5">
          <div className="flex items-center gap-2">
            <ShieldCheck className="size-4 text-success" aria-hidden />
            <h2 className="text-card font-semibold">Backend verifies</h2>
          </div>
          <ul className="mt-2 space-y-1.5 text-xs text-muted-foreground">
            <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-success" aria-hidden /> SQLGlot AST validation</li>
            <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-success" aria-hidden /> Read-only execution and row limits</li>
            <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-success" aria-hidden /> Evidence trail on the result page</li>
          </ul>
        </Card>
      </div>

      <p className="mt-5 text-[11px] leading-5 text-subtle-foreground">
        Full results open in the analysis workspace, where you can inspect generated SQL, returned rows, insights and limitations.
      </p>
    </div>
  );
}
