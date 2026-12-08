"use client";

import { useRouter } from "next/navigation";

import { ExploreWorkspace } from "@/components/explore/explore-workspace";

export function ExploreClient({ initialDatasetId }: { initialDatasetId?: string }) {
  const router = useRouter();

  return (
    <ExploreWorkspace
      initialDatasetId={initialDatasetId}
      onDatasetChange={(id) => {
        router.replace(`/explore?dataset=${encodeURIComponent(id)}`, { scroll: false });
      }}
    />
  );
}
