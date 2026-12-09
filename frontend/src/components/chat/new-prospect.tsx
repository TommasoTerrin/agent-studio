"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { BriefForm } from "@/components/chat/brief-form";
import {
  createConversation,
  EMPTY_BRIEF,
  fieldLimits,
  pendingBriefKey,
  type AgentInfo,
  type Brief,
} from "@/lib/studio";

// Creates the conversation, then hands the first brief to the conversation page, which sends it
// and streams the run (the chat hook lives there).
export function NewProspect({ agent, balance }: { agent: AgentInfo; balance: number }) {
  const router = useRouter();
  const limits = useMemo(() => fieldLimits(agent), [agent]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start(brief: Brief) {
    setPending(true);
    setError(null);
    const id = await createConversation(agent.id);
    if (!id) {
      setError("The conversation could not be created. Try again in a moment.");
      setPending(false);
      return;
    }
    sessionStorage.setItem(pendingBriefKey(id), JSON.stringify(brief));
    router.push(`/c/${id}`);
  }

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6">
        <h1 className="text-3xl sm:text-4xl">New prospect</h1>
        <p className="mt-3 max-w-[60ch] text-muted-foreground">
          {agent.description} Paste the opportunity below; the document is built from the candidate
          profile, never invented.
        </p>
        {error ? (
          <p role="alert" className="mt-6 border-l-2 border-destructive pl-3 text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <div className="mt-8">
          <BriefForm
            initial={EMPTY_BRIEF}
            limits={limits}
            cost={agent.credit_cost}
            balance={balance}
            disabled={pending}
            onSubmit={start}
          />
        </div>
      </div>
    </div>
  );
}
