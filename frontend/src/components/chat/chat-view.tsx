"use client";

import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport } from "ai";
import { PlusIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { ArtifactPanel } from "@/components/chat/artifact-panel";
import {
  Conversation,
  ConversationContent,
  ConversationScrollButton,
} from "@/components/chat/conversation";
import { Message, MessageContent } from "@/components/chat/message";
import { AssistantParts, RunStatusLine, UserParts, lastActionKind, messageKind } from "@/components/chat/message-parts";
import { ScreeningForm } from "@/components/chat/screening-form";
import { Button } from "@/components/ui/button";
import {
  actionCost,
  describeRunError,
  EMPTY_INPUT,
  lastInput,
  pendingBriefKey,
  runCostFor,
  screeningLimits,
  screeningSummary,
  toStudioMessages,
  type AgentInfo,
  type ArtifactData,
  type ConversationDetail,
  type RunInput,
  type ScreeningInput,
  type StudioMessage,
} from "@/lib/studio";

type Props = {
  conversationId: string;
  initialMessages: StudioMessage[];
  /** null when the conversation's agent is no longer registered: the page is read-only. */
  agent: AgentInfo | null;
  balance: number;
};

export function ChatView({ conversationId, initialMessages, agent, balance }: Props) {
  const router = useRouter();
  const [notice, setNotice] = useState<string | null>(null);
  const [composerOpen, setComposerOpen] = useState(false);
  const [artifact, setArtifact] = useState<ArtifactData | null>(null);
  const cost = useRef(agent?.credit_cost ?? 0);
  const kind = useRef<RunInput["kind"]>("screen");

  // The structured input is authoritative on the backend; the UI message is its text summary.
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
    const initial = describeRunError(error, {
      balance,
      cost: cost.current,
      kind: kind.current,
    });
    if (!initial.rejected) {
      setNotice(initial.message);
      await syncFromServer();
    } else {
      // Refused before anything started: drop the optimistic input, nothing was charged.
      setMessages((current) => (current.at(-1)?.role === "user" ? current.slice(0, -1) : current));
      // The balance in the message must be the real one, not the one rendered with the page.
      const current = initial.code === "insufficient_credits" ? await currentBalance() : balance;
      setNotice(
        describeRunError(error, { balance: current, cost: cost.current, kind: kind.current })
          .message,
      );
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

  // `input` travels as per-request body and is authoritative. The UI message carries only the
  // text summary (plus the screening brief, so a follow-up can prefill before a reload).
  function submit(input: RunInput, text: string) {
    if (!agent) return;
    cost.current = runCostFor(input, agent);
    kind.current = input.kind;
    const parts: StudioMessage["parts"] = [{ type: "text", text }];
    if (input.kind === "screen") parts.push({ type: "data-brief", data: input });
    void sendMessage({ role: "user", parts }, { body: { input } });
  }

  function startRun(input: RunInput, text: string) {
    setNotice(null);
    setComposerOpen(false);
    submit(input, text);
  }

  function runScreening(input: ScreeningInput) {
    startRun(input, screeningSummary(input));
  }

  // A conversation created from /c/new carries its first input in sessionStorage.
  useEffect(() => {
    if (!agent) return; // a read-only conversation never consumes a pending input
    const key = pendingBriefKey(conversationId);
    const stored = sessionStorage.getItem(key);
    if (!stored) return;
    sessionStorage.removeItem(key); // first, so a double effect cannot send twice
    try {
      const input = JSON.parse(stored) as ScreeningInput;
      submit(input, screeningSummary(input));
    } catch {
      // An unreadable input is dropped; the empty composer is shown instead.
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `submit` only closes over `sendMessage`
  }, [conversationId, sendMessage, agent]);

  const previous = lastInput(messages);
  const waitingForFirstChunk = status === "submitted";
  const currentKind = lastActionKind(messages);

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <Conversation className="min-h-0">
          <ConversationContent className="mx-auto w-full max-w-3xl gap-6 px-4 py-6 sm:px-6">
            {messages.length === 0 && agent ? (
              <div className="max-w-xl py-4">
                <h1 className="text-3xl sm:text-4xl">New screening</h1>
                <p className="mt-3 text-muted-foreground">
                  {agent.description} Paste the postings below; every claim in the report traces
                  back to the candidate profile.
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
                      kind={messageKind(message, currentKind)}
                      openArtifactId={artifact?.id ?? null}
                      onOpenArtifact={setArtifact}
                      busy={busy}
                      balance={balance}
                      tailorCost={agent ? actionCost(agent, "tailor") : 0}
                      onRun={agent ? startRun : null}
                    />
                  )}
                </MessageContent>
              </Message>
            ))}
            {waitingForFirstChunk ? (
              <Message from="assistant">
                <MessageContent>
                  <RunStatusLine status="starting" kind={currentKind} />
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
            {!agent ? (
              <p className="border-l-2 border-border pl-3 text-sm text-muted-foreground">
                This conversation was created with an agent that has been retired. Its documents
                stay available; start a new screening to continue.
              </p>
            ) : composerOpen || messages.length === 0 ? (
              <ScreeningForm
                // A new key re-seeds the fields whenever the prefill source changes.
                key={previous ? JSON.stringify(previous) : "empty"}
                initial={previous ?? EMPTY_INPUT}
                limits={screeningLimits(agent)}
                agent={agent}
                balance={balance}
                disabled={busy}
                submitLabel={messages.length === 0 ? "Screen postings" : "Run again"}
                onSubmit={runScreening}
              />
            ) : (
              <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={() => setComposerOpen(true)}
                >
                  <PlusIcon aria-hidden /> Edit postings and run again
                </Button>
                <p className="text-sm text-muted-foreground">
                  {busy
                    ? "A run is in progress."
                    : `Balance ${balance} · ${agent.credit_cost} ${agent.credit_cost === 1 ? "credit" : "credits"} per ${agent.cost_unit_size} ${agent.cost_unit_size === 1 ? "posting" : "postings"}`}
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
