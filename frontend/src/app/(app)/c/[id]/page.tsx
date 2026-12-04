import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ChatView } from "@/components/chat/chat-view";
import { backendGet } from "@/lib/backend";
import { getSession } from "@/lib/session";
import { toStudioMessages, type AgentInfo, type ConversationDetail } from "@/lib/studio";

export const metadata: Metadata = { title: "Prospect" };

export default async function ConversationPage({ params }: PageProps<"/c/[id]">) {
  const { id } = await params;
  const [conversation, agents, session] = await Promise.all([
    backendGet<ConversationDetail>(`/api/v1/conversations/${encodeURIComponent(id)}`),
    backendGet<AgentInfo[]>("/api/v1/agents"),
    getSession(),
  ]);
  // Another user's conversation and a malformed id both read as "not found".
  if (!conversation.data) notFound();
  const agent = agents.data?.find((a) => a.id === conversation.data?.agent_id);
  if (!agent) notFound();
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
