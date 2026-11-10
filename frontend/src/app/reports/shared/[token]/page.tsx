"use client";

import * as React from "react";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import type { SharedReportPayload } from "@/lib/types";
import { SharedBlockView } from "@/components/reports/report-distribution";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Public shared report page (spec §34/§35): presentation-first. No editing
 * controls, no SQL, no internal ids — only the sanitized share payload, which
 * groups blocks by POSITIONAL section index (never a report id).
 */
export default function SharedReportPage() {
  const params = useParams<{ token: string }>();
  const [report, setReport] = React.useState<SharedReportPayload | null>(null);
  const [notFound, setNotFound] = React.useState(false);

  React.useEffect(() => {
    let alive = true;
    setReport(null);
    setNotFound(false);
    api
      .getSharedReport(params.token)
      .then((payload) => alive && setReport(payload))
      .catch(() => alive && setNotFound(true));
    return () => {
      alive = false;
    };
  }, [params.token]);

  if (notFound) {
    return (
      <div className="mx-auto w-full max-w-3xl px-6 py-24 text-center">
        <h1 className="text-lg font-semibold">This report link is no longer available.</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          The link may have been disabled by the report&apos;s owner, or it never existed.
        </p>
      </div>
    );
  }

  if (!report) {
    return (
      <div className="mx-auto w-full max-w-4xl space-y-6 px-6 py-16" aria-busy="true">
        <Skeleton className="h-10 w-80" />
        <Skeleton className="h-4 w-full max-w-md" />
        <div className="grid gap-4 md:grid-cols-2">
          <Skeleton className="h-44 rounded-xl" />
          <Skeleton className="h-44 rounded-xl" />
        </div>
      </div>
    );
  }

  const startBlocks = report.blocks.filter((b) => b.section_index === null);

  return (
    <div className="mx-auto w-full max-w-4xl px-6 py-12 lg:px-10">
      <header className="text-center">
        <h1 className="text-2xl font-semibold tracking-tight">{report.name}</h1>
        {report.description ? (
          <p className="mx-auto mt-2 max-w-xl text-sm leading-relaxed text-muted-foreground">{report.description}</p>
        ) : null}
        <p className="mt-2 text-xs text-subtle-foreground">
          Source: {report.source_label} · Shared {new Date(report.shared_at).toLocaleDateString()}
        </p>
      </header>

      <div className="mt-10 space-y-10">
        {startBlocks.length > 0 ? (
          <div className="grid items-start gap-4 md:grid-cols-2">
            {startBlocks.map((b) => (
              <SharedBlockView key={b.position} block={b} />
            ))}
          </div>
        ) : null}
        {report.sections.map((s, index) => {
          const sectionBlocks = report.blocks.filter((b) => b.section_index === index);
          return (
            <section key={index} aria-label={s.title}>
              <h2 className="mb-4 border-b border-border pb-2 text-base font-semibold tracking-tight">{s.title}</h2>
              {sectionBlocks.length === 0 ? (
                <p className="text-sm text-muted-foreground">This section is empty.</p>
              ) : (
                <div className="grid items-start gap-4 md:grid-cols-2">
                  {sectionBlocks.map((b) => (
                    <SharedBlockView key={b.position} block={b} />
                  ))}
                </div>
              )}
            </section>
          );
        })}
      </div>

      <footer className="mt-16 border-t border-border pt-6 text-center">
        <p className="text-xs font-semibold text-accent">{report.branding}</p>
        <p className="mt-1 text-[11px] text-subtle-foreground">
          &quot;Verified&quot; means the analysis passed Souly&apos;s validation and execution pipeline.
        </p>
      </footer>
    </div>
  );
}
