import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Tracker } from "@/components/workout/tracker";
import { backendPublicGet } from "@/lib/backend";
import type { TrackerState } from "@/lib/workouts";

export const metadata: Metadata = { title: "Workout tracker" };

// The tracker lives outside the signed-in group: the token in the link is the only credential.
export default async function TrackerPage({ params }: PageProps<"/w/[token]">) {
  const { token } = await params;
  const result = await backendPublicGet<TrackerState>(
    `/api/v1/public/workouts/${encodeURIComponent(token)}`,
  );
  // An unknown token and a regenerated one are the same 404.
  if (result.status === 404) notFound();
  if (!result.data) throw new Error(`Tracker unavailable (status ${result.status})`);
  return <Tracker token={token} initial={result.data} />;
}
