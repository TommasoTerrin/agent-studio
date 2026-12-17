import type { UIMessage } from "ai";

// Shapes shared by the chat workspace. They mirror the FastAPI responses; no logic lives here
// beyond presentation helpers (limits from the agent's JSON schema, error copy).

export type Posting = { text: string; label: string };

export type ScreeningInput = {
  kind: "screen";
  postings: Posting[];
  context: string;
};

/** Run input for one screened posting of the same conversation (1-based input position). */
export type TailorInput = {
  kind: "tailor";
  source_run_id: string;
  posting_index: number;
};

/** Run input that renders the two-page CV with a summary and an approved headline. */
export type RenderCvInput = {
  kind: "render_cv";
  source_run_id: string;
  summary: string;
  headline: string;
};

export type RunInput = ScreeningInput | TailorInput | RenderCvInput;

export type RunStatus = "running" | "rendering" | "succeeded" | "failed";
export type RunData = { run_id: string; status: RunStatus };
export type ArtifactData = { id: string; title: string; mime_type: string };

export type ScreeningPosting = { index: number; name: string; score: number; rank: number };
export type ScreeningPostingsData = { run_id: string; postings: ScreeningPosting[] };

export type Priority = "must_have" | "nice_to_have";
export type RequirementStatus = "met" | "partial" | "missing";

export type RequirementRef = {
  ref: number;
  requirement: string;
  priority: Priority;
  status: RequirementStatus;
};

export type EvidenceRef = { id: string; kind: string; label: string };

export type ProposalSentence = {
  text: string;
  requirements: RequirementRef[];
  evidence: EvidenceRef[];
  dropped_ids: string[];
  dropped_refs: number[];
};

/** The `data-summary-proposal` part of a succeeded tailor run (its stored output plus run id). */
export type SummaryProposalData = {
  run_id: string;
  source_run_id: string;
  posting_index: number;
  posting_name: string;
  posting_score: number;
  headline: string;
  headline_options: string[];
  summary: string;
  word_count: number;
  sentences: ProposalSentence[];
};

export type StudioMessage = UIMessage<
  unknown,
  {
    run: RunData;
    artifact: ArtifactData;
    brief: ScreeningInput;
    screening: ScreeningPostingsData;
    "summary-proposal": SummaryProposalData;
  }
>;

type SchemaField = { minLength?: number; maxLength?: number; maxItems?: number };

export type AgentInfo = {
  id: string;
  name: string;
  description: string;
  credit_cost: number;
  cost_unit_size: number;
  /** Fixed cost of each additional action the agent supports (e.g. tailor, render_cv). */
  action_costs: Record<string, number>;
  input_schema: {
    properties?: Record<string, SchemaField>;
    $defs?: Record<string, { properties?: Record<string, SchemaField> }>;
  };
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

export const EMPTY_INPUT: ScreeningInput = {
  kind: "screen",
  postings: [{ text: "", label: "" }],
  context: "",
};

export function toStudioMessages(stored: StoredMessage[]): StudioMessage[] {
  return stored.map((m) => ({ id: m.id, role: m.role, parts: m.parts }));
}

/**
 * The latest input the conversation was run with, for prefilling a follow-up run. Older
 * conversations carry a brief that has no postings; those are ignored.
 */
export function lastInput(messages: StudioMessage[]): ScreeningInput | null {
  for (const message of [...messages].reverse()) {
    for (const part of message.parts) {
      if (part.type === "data-brief" && Array.isArray(part.data?.postings)) return part.data;
    }
  }
  return null;
}

export type ScreeningLimits = {
  maxPostings: number;
  text: { min: number; max: number };
  label: { max: number };
  context: { max: number };
};

const FALLBACK_LIMITS: ScreeningLimits = {
  maxPostings: 6,
  text: { min: 50, max: 20000 },
  label: { max: 200 },
  context: { max: 4000 },
};

/** Limits come from the agent's input schema so they never drift from the backend. */
export function screeningLimits(agent: AgentInfo): ScreeningLimits {
  const properties = agent.input_schema.properties ?? {};
  // The screening variant is one branch of the input union (`$defs.ScreeningInput`); older
  // agents exposed its fields at the top level.
  const screening = agent.input_schema.$defs?.ScreeningInput?.properties ?? properties;
  const posting = agent.input_schema.$defs?.Posting?.properties ?? {};
  const text = posting.text ?? {};
  const label = posting.label ?? {};
  const context = screening.context ?? properties.context ?? {};
  return {
    maxPostings: screening.postings?.maxItems ?? FALLBACK_LIMITS.maxPostings,
    text: {
      min: text.minLength ?? FALLBACK_LIMITS.text.min,
      max: text.maxLength ?? FALLBACK_LIMITS.text.max,
    },
    label: { max: label.maxLength ?? FALLBACK_LIMITS.label.max },
    context: { max: context.maxLength ?? FALLBACK_LIMITS.context.max },
  };
}

/** Mirrors the backend: one charge per `cost_unit_size` postings, rounded up. */
export function runCost(postings: number, agent: AgentInfo): number {
  const unit = Math.max(1, agent.cost_unit_size);
  return agent.credit_cost * Math.max(1, Math.ceil(postings / unit));
}

/** Fixed cost of an additional action from the agent listing (0 when not listed). */
export function actionCost(agent: AgentInfo, action: "tailor" | "render_cv"): number {
  const value = agent.action_costs?.[action];
  return typeof value === "number" ? value : 0;
}

/** The cost of one run input: screening scales with the postings, other actions are fixed. */
export function runCostFor(input: RunInput, agent: AgentInfo): number {
  if (input.kind === "screen") return runCost(input.postings.length, agent);
  return actionCost(agent, input.kind);
}

/** The text the user sees for their input in the conversation. */
export function screeningSummary(input: ScreeningInput): string {
  const count = input.postings.length;
  const lines = input.postings.map((posting, index) => {
    const label = posting.label.trim();
    if (label) return label;
    const text = posting.text.trim().replace(/\s+/g, " ");
    if (!text) return `Posting ${index + 1}`;
    return text.length > 80 ? `${text.slice(0, 79)}…` : text;
  });
  return [`Screening of ${count} ${count === 1 ? "posting" : "postings"}`, ...lines].join("\n");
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
  context: { balance: number; cost: number; kind?: RunInput["kind"] },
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
    const invalidInput =
      context.kind === "tailor" || context.kind === "render_cv"
        ? "The input was not accepted. Check the summary and headline, then try again. Nothing was charged."
        : "The input was not accepted. Check that each posting is within its limits. Nothing was charged.";
    const messages: Record<string, string> = {
      insufficient_credits: `You don't have enough credits for this run. It costs ${credits(context.cost)} and your balance is ${context.balance}.`,
      run_in_progress:
        "Another run is still in progress. Wait for it to finish, then submit again. Nothing was charged.",
      validation_error: invalidInput,
      not_authenticated: "Your session has expired. Sign in again to continue.",
      csrf_failed: "This request was blocked. Reload the page and try again.",
      not_found: "This conversation no longer exists.",
      source_run_not_found: "This result is no longer available; run the screening again.",
      invalid_source_run: "This result is no longer available; run the screening again.",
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
