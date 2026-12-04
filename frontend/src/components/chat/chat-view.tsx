"use client";

import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport } from "ai";
import { PlusIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { ArtifactPanel } from "@/components/chat/artifact-panel";
import { BriefForm } from "@/components/chat/brief-form";
import {
  Conversation,
  ConversationContent,
  ConversationScrollButton,
} from "@/components/chat/conversation";
import { Message, MessageContent } from "@/components/chat/message";
import { AssistantParts, RunStatusLine, UserParts } from "@/components/chat/message-parts";
import { Button } from "@/components/ui/button";
import {
  briefSummary,
  describeRunError,
  EMPTY_BRIEF,
  fieldLimits,
  lastBrief,
  pendingBriefKey,
  toStudioMessages,
  type AgentInfo,
  type ArtifactData,
  type Brief,
  type ConversationDetail,
  type StudioMessage,
} from "@/lib/studio";

type Props = {
  conversationId: string;
  initialMessages: StudioMessage[];
  agent: AgentInfo;
  balance: number;
};

export function ChatView({ conversationId, initialMessages, agent, balance }: Props) {
  const router = useRouter();
  const [notice, setNotice] = useState<string | null>(null);
  const [composerOpen, setComposerOpen] = useState(false);
  const [artifact, setArtifact] = useState<ArtifactData | null>(null);
  const limits = useMemo(() => fieldLimits(agent), [agent]);

  // The structured brief is authoritative on the backend; the UI message is its text summary.
  const transport = useMemo(
    () =>
      new DefaultChatTransport<StudioMessage>({
        api: `/api/v1/conversations/${conversationId}/messages`,
        credentials: "same-origin",
        prepareSendMessagesRequest: ({ id, messages, body }) => ({
          body: { ...body, id, message: messages[messages.length - 1] },
        }),
      }),
    [conversationId],
  );

  const { messages, sendMessage, setMessages, status } = useChat<StudioMessage>({
    id: conversationId,
    messages: initialMessages,
    transport,
    onError: (error) => {
      void handleError(error);
    },
    onFinish: () => router.refresh(), // balance in the header and the history titles
  });

  async function handleError(error: unknown) {
    const initial = describeRunError(error, { balance, cost: agent.credit_cost });
    if (!initial.rejected) {
      setNotice(initial.message);
      await syncFromServer();
    } else {
      // Refused before anything started: drop the optimistic brief, nothing was charged.
      setMessages((current) => (current.at(-1)?.role === "user" ? current.slice(0, -1) : current));
      // The balance in the message must be the real one, not the one rendered with the page.
      const current = initial.code === "insufficient_credits" ? await currentBalance() : balance;
      setNotice(describeRunError(error, { balance: current, cost: agent.credit_cost }).message);
    }
    router.refresh();
  }

  async function currentBalance(): Promise<number> {
    try {
      const response = await fetch("/api/v1/auth/me");
      if (response.ok) return ((await response.json()) as { credits: number }).credits;
    } catch {
      // fall back to the balance rendered with the page
    }
    return balance;
  }

  async function syncFromServer() {
    try {
      const response = await fetch(`/api/v1/conversations/${conversationId}`);
      if (response.ok) {
        const detail = (await response.json()) as ConversationDetail;
        setMessages(toStudioMessages(detail.messages));
      }
    } catch {
      // keep what is on screen; a reload shows the persisted state
    }
  }

  const busy = status === "submitted" || status === "streaming";

  // `input` travels as per-request body and is authoritative. The UI message carries the text
  // summary plus the brief itself, so a follow-up can prefill before the page is ever reloaded.
  function submit(brief: Brief) {
    void sendMessage(
      {
        role: "user",
        parts: [
          { type: "text", text: briefSummary(brief) },
          { type: "data-brief", data: brief },
        ],
      },
      { body: { input: brief } },
    );
  }

  function run(brief: Brief) {
    setNotice(null);
    setComposerOpen(false);
    submit(brief);
  }

  // A conversation created from /c/new carries its first brief in sessionStorage.
  useEffect(() => {
    const key = pendingBriefKey(conversationId);
    const stored = sessionStorage.getItem(key);
    if (!stored) return;
    sessionStorage.removeItem(key); // first, so a double effect cannot send twice
    try {
      submit(JSON.parse(stored) as Brief);
    } catch {
      // An unreadable brief is dropped; the empty composer is shown instead.
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `submit` only closes over `sendMessage`
  }, [conversationId, sendMessage]);

  const previous = lastBrief(messages);
  const waitingForFirstChunk = status === "submitted";

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <Conversation className="min-h-0">
          <ConversationContent className="mx-auto w-full max-w-3xl gap-6 px-4 py-6 sm:px-6">
            {messages.length === 0 ? (
              <div className="max-w-xl py-4">
                <h1 className="text-3xl sm:text-4xl">New prospect</h1>
                <p className="mt-3 text-muted-foreground">
                  {agent.description} Paste the opportunity below; the document is built from the
                  candidate profile, never invented.
                </p>
              </div>
            ) : null}
            {messages.map((message) => (
              <Message key={message.id} from={message.role}>
                <MessageContent>
                  {message.role === "user" ? (
                    <UserParts message={message} />
                  ) : (
                    <AssistantParts
                      message={message}
                      openArtifactId={artifact?.id ?? null}
                      onOpenArtifact={setArtifact}
                    />
                  )}
                </MessageContent>
              </Message>
            ))}
            {waitingForFirstChunk ? (
              <Message from="assistant">
                <MessageContent>
                  <RunStatusLine status="starting" />
                </MessageContent>
              </Message>
            ) : null}
          </ConversationContent>
          <ConversationScrollButton />
        </Conversation>

        <div className="border-t border-border bg-background">
          <div className="mx-auto w-full max-w-3xl px-4 py-4 sm:px-6">
            {notice ? (
              <p
                role="alert"
                className="mb-4 border-l-2 border-destructive pl-3 text-sm text-destructive"
              >
                {notice}
              </p>
            ) : null}
            {composerOpen || messages.length === 0 ? (
              <BriefForm
                // A new key re-seeds the fields whenever the prefill source changes.
                key={previous ? JSON.stringify(previous) : "empty"}
                initial={previous ?? EMPTY_BRIEF}
                limits={limits}
                cost={agent.credit_cost}
                balance={balance}
                disabled={busy}
                submitLabel={messages.length === 0 ? "Generate prospect" : "Run again"}
                onSubmit={run}
              />
            ) : (
              <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={() => setComposerOpen(true)}
                >
                  <PlusIcon aria-hidden /> Edit brief and run again
                </Button>
                <p className="text-sm text-muted-foreground">
                  {busy
                    ? "A run is in progress."
                    : `Balance ${balance} · ${agent.credit_cost} per run`}
                </p>
              </div>
            )}
          </div>
        </div>
      </div>
      {artifact ? <ArtifactPanel artifact={artifact} onClose={() => setArtifact(null)} /> : null}
    </div>
  );
}
