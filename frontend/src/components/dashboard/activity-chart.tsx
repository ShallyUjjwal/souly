"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BarChart3 } from "lucide-react";

import {
  chartAxisProps,
  chartGridProps,
  tooltipItemStyle,
  tooltipLabelStyle,
  tooltipStyle,
} from "@/components/charts/chart-theme";
import { ChartCard } from "@/components/ui/chart-card";
import { EmptyState } from "@/components/ui/feedback";

export interface ActivityPoint {
  period: string;
  dateLabel: string;
  datasets: number;
  analyses: number;
  reports: number;
}

const SERIES = [
  { key: "datasets", label: "Datasets", color: "var(--chart-1)" },
  { key: "analyses", label: "Analyses", color: "var(--chart-2)" },
  { key: "reports", label: "Reports", color: "var(--chart-3)" },
] as const;

export function ActivityChart({ data }: { data: ActivityPoint[] }) {
  const total = data.reduce(
    (sum, point) => sum + point.datasets + point.analyses + point.reports,
    0,
  );

  return (
    <ChartCard
      title="Activity"
      description="Datasets, analyses and reports created over the last six months."
      footer="Derived only from records loaded from your workspace."
      className="min-w-0"
    >
      {total === 0 ? (
        <EmptyState
          compact
          icon={<BarChart3 aria-hidden />}
          title="No activity in this window"
          description="Upload a dataset or ask a question to start building a verified trail."
          className="my-2"
        />
      ) : (
        <>
          <div className="flex h-[204px] w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: -20 }}>
                <CartesianGrid {...chartGridProps} />
                <XAxis dataKey="period" {...chartAxisProps} />
                <YAxis allowDecimals={false} width={36} {...chartAxisProps} />
                <Tooltip
                  contentStyle={tooltipStyle}
                  itemStyle={tooltipItemStyle}
                  labelStyle={tooltipLabelStyle}
                  labelFormatter={(_, payload) =>
                    payload?.[0]?.payload?.dateLabel ?? ""
                  }
                  cursor={{ fill: "var(--surface-muted)" }}
                />
                {SERIES.map((series) => (
                  <Bar
                    key={series.key}
                    dataKey={series.key}
                    name={series.label}
                    stackId="activity"
                    fill={series.color}
                    radius={[2, 2, 0, 0]}
                    maxBarSize={28}
                    isAnimationActive={false}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1.5 pb-1">
            {SERIES.map((series) => (
              <span key={series.key} className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                <span
                  className="size-1.5 rounded-full"
                  style={{ backgroundColor: series.color }}
                  aria-hidden
                />
                {series.label}
              </span>
            ))}
          </div>
        </>
      )}
    </ChartCard>
  );
}
