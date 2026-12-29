import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";
import { WorkoutChat } from "@/components/workout/workout-chat";
import { backendGet } from "@/lib/backend";
import { getSession } from "@/lib/session";
import type { AgentInfo, ConversationDetail } from "@/lib/studio";
import { toWorkoutMessages, WORKOUT_AGENT } from "@/lib/workouts";

export const metadata: Metadata = { title: "Workout plan" };

export default async function WorkoutConversationPage({ params }: PageProps<"/workouts/c/[id]">) {
  const { id } = await params;
  const [conversation, agents, session] = await Promise.all([
    backendGet<ConversationDetail>(`/api/v1/conversations/${encodeURIComponent(id)}`),
    backendGet<AgentInfo[]>("/api/v1/agents"),
    getSession(),
  ]);
  // Another user's conversation and a malformed id both read as "not found".
  if (!conversation.data) notFound();
  // A conversation of another agent opens in the screening workspace.
  if (conversation.data.agent_id !== WORKOUT_AGENT) redirect(`/c/${conversation.data.id}`);
  if (!agents.data) throw new Error(`Agent catalog unavailable (status ${agents.status})`);
  const agent = agents.data.find((a) => a.id === WORKOUT_AGENT) ?? null;
  return (
    <WorkoutChat
      key={conversation.data.id}
      conversationId={conversation.data.id}
      initialMessages={toWorkoutMessages(conversation.data.messages)}
      agent={agent}
      balance={session?.credits ?? 0}
    />
  );
}
