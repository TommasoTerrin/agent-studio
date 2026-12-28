import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";
import { ChatView } from "@/components/chat/chat-view";
import { backendGet } from "@/lib/backend";
import { getSession } from "@/lib/session";
import { toStudioMessages, type AgentInfo, type ConversationDetail } from "@/lib/studio";

export const metadata: Metadata = { title: "Screening" };

export default async function ConversationPage({ params }: PageProps<"/c/[id]">) {
  const { id } = await params;
  const [conversation, agents, session] = await Promise.all([
    backendGet<ConversationDetail>(`/api/v1/conversations/${encodeURIComponent(id)}`),
    backendGet<AgentInfo[]>("/api/v1/agents"),
    getSession(),
  ]);
  // Another user's conversation and a malformed id both read as "not found".
  if (!conversation.data) notFound();
  // A workout conversation opened here lands in its own workspace.
  if (conversation.data.agent_id === "workout") redirect(`/workouts/c/${conversation.data.id}`);
  // A failed catalog fetch is an error, not a retired agent: otherwise a live conversation would
  // lose its composer and its pending first input.
  if (!agents.data) throw new Error(`Agent catalog unavailable (status ${agents.status})`);
  // A retired agent is still readable: the page renders its messages without a composer.
  const agent = agents.data.find((a) => a.id === conversation.data?.agent_id) ?? null;
  return (
    <ChatView
      key={conversation.data.id}
      conversationId={conversation.data.id}
      initialMessages={toStudioMessages(conversation.data.messages)}
      agent={agent}
      balance={session?.credits ?? 0}
    />
  );
}
