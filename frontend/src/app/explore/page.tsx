import { ExploreClient } from "./explore-client";

export default async function ExplorePage({
  searchParams,
}: {
  searchParams: Promise<{ dataset?: string | string[] }>;
}) {
  const params = await searchParams;
  const datasetId = Array.isArray(params.dataset) ? params.dataset[0] : params.dataset;

  return <ExploreClient initialDatasetId={datasetId} />;
}
