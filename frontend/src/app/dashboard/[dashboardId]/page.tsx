"use client";

import * as React from "react";
import { useParams } from "next/navigation";

import { DashboardStudio } from "@/components/dashboards/dashboard-studio";

export default function DashboardBoardPage() {
  const params = useParams<{ dashboardId: string }>();
  return <DashboardStudio key={params.dashboardId} dashboardId={params.dashboardId} />;
}
