import type { UIMessage } from "ai";

// Shapes shared by the chat workspace. They mirror the FastAPI responses; no logic lives here
// beyond presentation helpers (limits from the agent's JSON schema, error copy).

export type Brief = {
  company_name: string;
  company_context: string;
  role_title: string;
  job_description: string;
  additional_instructions: string;
};

export type RunStatus = "running" | "rendering" | "succeeded" | "failed";
export type RunData = { run_id: string; status: RunStatus };
export type ArtifactData = { id: string; title: string; mime_type: string };

export type StudioMessage = UIMessage<
  unknown,
  { run: RunData; artifact: ArtifactData; brief: Brief }
>;

export type AgentInfo = {
  id: string;
  name: string;
  description: string;
  credit_cost: number;
  input_schema: { properties?: Record<string, { minLength?: number; maxLength?: number }> };
};

export type ConversationSummary = {
  id: string;
  agent_id: string;
  title: string;
  created_at: string;
  updated_at: string;
};

export type StoredMessage = {
  id: string;
  seq: number;
  role: "user" | "assistant";
  parts: StudioMessage["parts"];
  run_id: string | null;
  created_at: string;
};

export type ConversationDetail = ConversationSummary & { messages: StoredMessage[] };

export const EMPTY_BRIEF: Brief = {
  company_name: "",
  company_context: "",
  role_title: "",
  job_description: "",
  additional_instructions: "",
};

export function toStudioMessages(stored: StoredMessage[]): StudioMessage[] {
  return stored.map((m) => ({ id: m.id, role: m.role, parts: m.parts }));
}

/** The latest brief the conversation was run with, for prefilling a follow-up run. */
export function lastBrief(messages: StudioMessage[]): Brief | null {
  for (const message of [...messages].reverse()) {
    for (const part of message.parts) {
      if (part.type === "data-brief") return part.data;
    }
  }
  return null;
}

export type FieldLimits = Record<keyof Brief, { min: number; max: number }>;

const FALLBACK_LIMITS: FieldLimits = {
  company_name: { min: 1, max: 200 },
  company_context: { min: 0, max: 8000 },
  role_title: { min: 1, max: 200 },
  job_description: { min: 50, max: 20000 },
  additional_instructions: { min: 0, max: 2000 },
};

/** Length limits come from the agent's input schema so they never drift from the backend. */
export function fieldLimits(agent: AgentInfo): FieldLimits {
  const properties = agent.input_schema.properties ?? {};
  const limits = { ...FALLBACK_LIMITS };
  for (const key of Object.keys(limits) as (keyof Brief)[]) {
    const property = properties[key];
    if (property) {
      limits[key] = {
        min: property.minLength ?? limits[key].min,
        max: property.maxLength ?? limits[key].max,
      };
    }
  }
  return limits;
}

/** The text the user sees for their brief in the conversation. */
export function briefSummary(brief: Brief): string {
  const description = brief.job_description.trim().replace(/\s+/g, " ");
  const excerpt = description.length > 280 ? `${description.slice(0, 277)}…` : description;
  return `${brief.role_title.trim()} at ${brief.company_name.trim()}\n\n${excerpt}`;
}

export type RunProblem = {
  /** True when the request was refused before a run started (nothing was added or charged). */
  rejected: boolean;
  code: string;
  message: string;
};

type Problem = { code?: string };

/** Turns a chat transport error into copy for people. Never shows raw response bodies. */
export function describeRunError(
  error: unknown,
  context: { balance: number; cost: number },
): RunProblem {
  const { statusCode, responseBody } = error as { statusCode?: number; responseBody?: string };
  if (typeof statusCode === "number") {
    let code = "unknown";
    try {
      code = (JSON.parse(responseBody ?? "{}") as Problem).code ?? "unknown";
    } catch {
      // not problem+json (e.g. a proxy error page): fall through to the generic copy
    }
    const credits = (n: number) => `${n} ${n === 1 ? "credit" : "credits"}`;
    const messages: Record<string, string> = {
      insufficient_credits: `You don't have enough credits for this run. It costs ${credits(context.cost)} and your balance is ${context.balance}.`,
      run_in_progress:
        "Another run is still in progress. Wait for it to finish, then submit again. Nothing was charged.",
      validation_error:
        "The brief was not accepted. Check that each field is within its length limit. Nothing was charged.",
      not_authenticated: "Your session has expired. Sign in again to continue.",
      csrf_failed: "This request was blocked. Reload the page and try again.",
      not_found: "This conversation no longer exists.",
    };
    return {
      rejected: true,
      code,
      message: messages[code] ?? "The request could not be completed. Nothing was charged.",
    };
  }
  const text = error instanceof Error ? error.message : "";
  return {
    rejected: false,
    code: "run_failed",
    message: text || "The connection was interrupted. Reload to see the latest state of this run.",
  };
}

export async function createConversation(agentId: string): Promise<string | null> {
  try {
    const response = await fetch("/api/v1/conversations", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ agent_id: agentId }),
    });
    if (!response.ok) return null;
    return ((await response.json()) as { id: string }).id;
  } catch {
    return null;
  }
}

export const pendingBriefKey = (conversationId: string) => `studio:pending:${conversationId}`;
