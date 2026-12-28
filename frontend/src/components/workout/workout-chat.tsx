"use client";

import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport } from "ai";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  Conversation,
  ConversationContent,
  ConversationScrollButton,
} from "@/components/chat/conversation";
import { Message, MessageContent, MessageResponse } from "@/components/chat/message";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { WorkoutDraftCard } from "@/components/workout/workout-draft-card";
import {
  describeRunError,
  type AgentInfo,
  type ConversationDetail,
  type RunStatus,
} from "@/lib/studio";
import { cn } from "@/lib/utils";
import {
  pendingDraftKey,
  toWorkoutMessages,
  workoutLimits,
  type WorkoutLimits,
  type WorkoutMessage,
} from "@/lib/workouts";

const PHASES: Record<RunStatus | "starting", string> = {
  starting: "Starting the run",
  running: "Drafting the plan",
  rendering: "Drafting the plan",
  succeeded: "Draft ready",
  failed: "The run failed",
};

const credits = (n: number) => `${n} ${n === 1 ? "credit" : "credits"}`;

function latestRunStatus(message: WorkoutMessage): RunStatus | null {
  let status: RunStatus | null = null;
  for (const part of message.parts) if (part.type === "data-run") status = part.data.status;
  return status;
}

function RunStatusLine({ status }: { status: RunStatus | "starting" }) {
  const active = status === "starting" || status === "running" || status === "rendering";
  return (
    <p
      role="status"
      className={cn(
        "flex items-center gap-2 text-sm",
        status === "failed" ? "text-destructive" : "text-muted-foreground",
      )}
    >
      <span
        aria-hidden
        className={cn(
          "size-2 rounded-full",
          active ? "animate-pulse bg-primary" : status === "failed" ? "bg-destructive" : "bg-primary",
        )}
      />
      {PHASES[status]}
      {active ? "…" : null}
    </p>
  );
}

type Props = {
  conversationId: string;
  initialMessages: WorkoutMessage[];
  /** null when the workout agent is no longer registered: the conversation is read-only. */
  agent: AgentInfo | null;
  balance: number;
};

export function WorkoutChat({ conversationId, initialMessages, agent, balance }: Props) {
  const router = useRouter();
  const [notice, setNotice] = useState<string | null>(null);
  const [description, setDescription] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const submitted = useRef("");
  const limits = useMemo<WorkoutLimits>(
    () =>
      agent
        ? workoutLimits(agent)
        : {
            description: { min: 1, max: 4000 },
            title: { max: 80 },
            name: { max: 60 },
            notes: { max: 300 },
            sets: { min: 1, max: 20 },
            reps: { min: 1, max: 100 },
            seconds: { min: 1, max: 3600 },
            load: { min: 0, max: 500 },
            rest: { min: 0, max: 900 },
          },
    [agent],
  );

  // The structured description is authoritative on the backend; the UI message carries its text.
  const transport = useMemo(
    () =>
      new DefaultChatTransport<WorkoutMessage>({
        api: `/api/v1/conversations/${conversationId}/messages`,
        credentials: "same-origin",
        prepareSendMessagesRequest: ({ id, messages, body }) => ({
          body: { ...body, id, message: messages[messages.length - 1] },
        }),
      }),
    [conversationId],
  );

  const { messages, sendMessage, setMessages, status } = useChat<WorkoutMessage>({
    id: conversationId,
    messages: initialMessages,
    transport,
    onError: (error) => {
      void handleError(error);
    },
    onFinish: () => router.refresh(), // balance in the header and the conversation title
  });

  const cost = agent?.credit_cost ?? 0;

  async function handleError(error: unknown) {
    const initial = describeRunError(error, { balance, cost });
    if (!initial.rejected) {
      setNotice(initial.message);
      await syncFromServer();
    } else {
      // Refused before anything started: drop the optimistic input and give the text back.
      setMessages((current) => (current.at(-1)?.role === "user" ? current.slice(0, -1) : current));
      setDescription(submitted.current);
      // The balance in the message must be the real one, not the one rendered with the page.
      const current = initial.code === "insufficient_credits" ? await currentBalance() : balance;
      setNotice(describeRunError(error, { balance: current, cost }).message);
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
        setMessages(toWorkoutMessages(detail.messages));
      }
    } catch {
      // keep what is on screen; a reload shows the persisted state
    }
  }

  const busy = status === "submitted" || status === "streaming";

  function draft(text: string) {
    if (!agent || busy) return;
    submitted.current = text;
    setNotice(null);
    setFormError(null);
    setDescription("");
    void sendMessage(
      { role: "user", parts: [{ type: "text", text }] },
      { body: { input: { kind: "draft", description: text } } },
    );
  }

  // A conversation created from /workouts/new carries its first description in sessionStorage.
  useEffect(() => {
    if (!agent) return; // a read-only conversation never consumes a pending description
    const key = pendingDraftKey(conversationId);
    const stored = sessionStorage.getItem(key);
    if (!stored) return;
    sessionStorage.removeItem(key); // first, so a double effect cannot send twice
    const text = stored.trim();
    if (!text) return;
    submitted.current = text;
    void sendMessage(
      { role: "user", parts: [{ type: "text", text }] },
      { body: { input: { kind: "draft", description: text } } },
    );
  }, [conversationId, sendMessage, agent]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = description.trim();
    if (text.length < limits.description.min) {
      setFormError("Describe the workout first.");
      return;
    }
    if (description.length > limits.description.max) {
      setFormError(`Keep the description within ${limits.description.max.toLocaleString("en")} characters.`);
      return;
    }
    draft(text);
  }

  const waitingForFirstChunk = status === "submitted";

  return (
    <div data-workspace className="flex min-h-0 flex-1 flex-col">
      <div className="mx-auto flex min-h-0 w-full max-w-3xl flex-1 flex-col">
        <Conversation className="min-h-0">
          <ConversationContent className="mx-auto w-full max-w-3xl gap-6 px-4 py-6 sm:px-6">
            {messages.length === 0 && agent ? (
              <div className="max-w-xl py-4">
                <h1 className="text-3xl sm:text-4xl">New workout plan</h1>
                <p className="mt-3 text-muted-foreground">{agent.description}</p>
              </div>
            ) : null}
            {messages.map((message) => (
              <Message key={message.id} from={message.role}>
                <MessageContent>
                  {message.role === "user" ? (
                    message.parts.map((part, index) =>
                      part.type === "text" ? (
                        <p key={index} className="whitespace-pre-wrap break-words">
                          {part.text}
                        </p>
                      ) : null,
                    )
                  ) : (
                    <AssistantParts message={message} idle={!busy} />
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
            {!agent ? (
              <p className="border-l-2 border-border pl-3 text-sm text-muted-foreground">
                This conversation was created with an agent that has been retired. Its drafts stay
                available; start a new plan to continue.
              </p>
            ) : (
              <form onSubmit={submit} noValidate className="flex flex-col gap-2.5">
                <Label htmlFor="draft-description" className="text-muted-foreground">
                  {messages.length === 0 ? "Workout description" : "Describe another plan"}
                </Label>
                <Textarea
                  id="draft-description"
                  name="description"
                  value={description}
                  onChange={(event) => {
                    setDescription(event.target.value);
                    if (formError) setFormError(null);
                  }}
                  rows={3}
                  disabled={busy}
                  aria-invalid={formError ? true : undefined}
                  aria-describedby={formError ? "draft-error" : "draft-hint"}
                  placeholder="Push day: bench press 4x8 at 60 kg, dips 3x10, plank 3x45s"
                />
                {formError ? (
                  <p id="draft-error" role="alert" className="text-sm text-destructive">
                    {formError}
                  </p>
                ) : null}
                <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
                  <Button type="submit" disabled={busy} className="px-3">
                    {busy ? "Drafting…" : messages.length === 0 ? "Draft plan" : "Draft a new plan"}
                  </Button>
                  <p id="draft-hint" className="text-sm text-muted-foreground">
                    {busy
                      ? "A draft is in progress."
                      : `${credits(cost)} per draft · balance ${balance}`}
                  </p>
                </div>
              </form>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function AssistantParts({ message, idle }: { message: WorkoutMessage; idle: boolean }) {
  const status = latestRunStatus(message);
  return (
    <>
      {status && status !== "succeeded" ? <RunStatusLine status={status} /> : null}
      {message.parts.map((part, index) => {
        if (part.type === "text") {
          return part.text ? <MessageResponse key={index}>{part.text}</MessageResponse> : null;
        }
        if (part.type === "data-workout-draft") {
          return <WorkoutDraftCard key={index} data={part.data} idle={idle} />;
        }
        return null;
      })}
    </>
  );
}
