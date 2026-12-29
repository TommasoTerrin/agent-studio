import type { Metadata } from "next";
import { NewWorkout } from "@/components/workout/new-workout";
import { backendGet } from "@/lib/backend";
import { getSession } from "@/lib/session";
import type { AgentInfo } from "@/lib/studio";
import { WORKOUT_AGENT } from "@/lib/workouts";

export const metadata: Metadata = { title: "New workout plan" };

export default async function NewWorkoutPage() {
  const [session, agents] = await Promise.all([
    getSession(),
    backendGet<AgentInfo[]>("/api/v1/agents"),
  ]);
  const agent = agents.data?.find((a) => a.id === WORKOUT_AGENT);
  if (!agent) {
    return (
      <p role="alert" className="text-destructive">
        The agent catalogue is unavailable right now. Reload in a moment.
      </p>
    );
  }
  return <NewWorkout agent={agent} balance={session?.credits ?? 0} />;
}
