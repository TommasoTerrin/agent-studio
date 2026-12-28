import type { UIMessage } from "ai";
import type { AgentInfo, RunData, StoredMessage } from "@/lib/studio";

// Shapes and fetchers of the workout tool. They mirror the FastAPI responses of
// `modules/workouts` and the `workout` agent; no logic beyond presentation helpers (limits from
// the agent's input schema, draft limits, tracker paths).

export const WORKOUT_AGENT = "workout";

export type ExerciseKind = "reps" | "time";

/** One exercise of a draft or of a saved plan. Unknown values are `null`, never invented. */
export type DraftExercise = {
  name: string;
  notes: string | null;
  kind: ExerciseKind;
  sets: number | null;
  reps_min: number | null;
  reps_max: number | null;
  seconds: number | null;
  load_kg: number | null;
  rest_s: number | null;
};

export type MissingField = "sets" | "reps_min" | "seconds";

/** A required value the description did not state, named by exercise position and field. */
export type MissingValue = { exercise: number; field: MissingField };

export type WorkoutDraft = { title: string; exercises: DraftExercise[]; remarks: string[] };

/** The `data-workout-draft` part of a succeeded draft run (its stored output plus run id). */
export type WorkoutDraftData = {
  run_id: string;
  draft: WorkoutDraft;
  missing: MissingValue[];
  remarks: string[];
};

export type WorkoutMessage = UIMessage<
  unknown,
  { run: RunData; "workout-draft": WorkoutDraftData }
>;

/** The persisted message parts of a workout conversation, typed as the workout chat renders them. */
export function toWorkoutMessages(stored: StoredMessage[]): WorkoutMessage[] {
  return stored.map((message) => ({
    id: message.id,
    role: message.role,
    // SAFETY: the server stores the agent's data parts as plain JSON; the workout chat reads only
    // `data-run` and `data-workout-draft` and ignores everything else.
    parts: message.parts as unknown as WorkoutMessage["parts"],
  }));
}

export type WorkoutLimits = {
  description: { min: number; max: number };
  title: { max: number };
  notes: { max: number };
  sets: { min: number; max: number };
  reps: { min: number; max: number };
  seconds: { min: number; max: number };
  load: { min: number; max: number };
  rest: { min: number; max: number };
};

/** The draft limits of the backend schemas, restated for the forms and the card. */
export const DRAFT_LIMITS = {
  title: { max: 80 },
  name: { max: 60 },
  notes: { max: 300 },
  sets: { min: 1, max: 20 },
  reps: { min: 1, max: 100 },
  seconds: { min: 1, max: 3600 },
  load: { min: 0, max: 500 },
  rest: { min: 0, max: 900 },
} as const;

const FALLBACK_DESCRIPTION = { min: 1, max: 4000 };

/** The description bounds come from the agent's input schema, so they never drift from it. */
export function workoutLimits(agent: AgentInfo): WorkoutLimits {
  const properties = agent.input_schema.properties ?? {};
  const draft = agent.input_schema.$defs?.DraftInput?.properties ?? properties;
  const description = draft.description ?? {};
  return {
    description: {
      min: description.minLength ?? FALLBACK_DESCRIPTION.min,
      max: description.maxLength ?? FALLBACK_DESCRIPTION.max,
    },
    ...DRAFT_LIMITS,
  };
}

/** A draft run costs the agent's flat price: one plan per description. */
export function draftCost(agent: AgentInfo): number {
  return agent.credit_cost;
}

export const pendingDraftKey = (conversationId: string) => `workout:pending:${conversationId}`;

// ---- Saved plans (signed-in API) ----

export type PlanOut = {
  id: string;
  title: string;
  /** The tracker path `/w/<token>`; the token is the only credential. */
  link: string;
  source_run_id: string;
  exercise_count: number;
  /** The values as saved; the saved card shows these, not the draft's. */
  exercises: DraftExercise[];
  created_at: string;
  last_session_at: string | null;
  session_count: number;
};

export type DraftEntry = {
  run_id: string;
  conversation_id: string;
  title: string;
  created_at: string;
};

export type WorkoutList = { plans: PlanOut[]; drafts: DraftEntry[] };

/** Whether a draft run already has a plan, so the card shows "Saved" after a reload. */
export type SavedState = { saved: boolean; plan: PlanOut | null };

export type FieldProblem = { loc: (string | number)[]; msg: string };

export type SaveFailure = {
  code: string;
  message: string;
  /** Field problems from a 422, keyed by the location path (`plan.exercises.2.reps_min`). */
  fields: Record<string, string>;
};

const SAVE_MESSAGES: Record<string, string> = {
  invalid_source_run: "This draft can no longer be saved. Start a new draft to get a fresh plan.",
  not_found: "This draft no longer exists.",
  not_authenticated: "Your session has expired. Sign in again to save the plan.",
  csrf_failed: "This request was blocked. Reload the page and try again.",
};

export type SaveResult = { ok: true; plan: PlanOut } | { ok: false; failure: SaveFailure };

/** Saves the confirmed plan for a draft run; free and idempotent per draft run. */
export async function savePlan(
  draftRunId: string,
  plan: { title: string; exercises: DraftExercise[] },
): Promise<SaveResult> {
  let response: Response;
  try {
    response = await fetch("/api/v1/workouts", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ draft_run_id: draftRunId, plan }),
    });
  } catch {
    return failure("bad_gateway");
  }
  if (response.ok) return { ok: true, plan: (await response.json()) as PlanOut };

  const problem = (await response.json().catch(() => ({}))) as {
    code?: string;
    errors?: FieldProblem[];
  };
  const code = problem.code ?? "unknown";
  const fields: Record<string, string> = {};
  for (const error of problem.errors ?? []) {
    // Locations are `["body", "plan", "exercises", index, field]`; the card keys by the tail.
    fields[error.loc.slice(2).join(".")] = error.msg;
  }
  const fallback =
    response.status === 422
      ? "Some values are still missing or out of range. Check the highlighted fields."
      : "The plan could not be saved. Try again in a moment.";
  return failure(code, SAVE_MESSAGES[code] ?? fallback, fields);
}

function failure(code: string, message?: string, fields: Record<string, string> = {}): SaveResult {
  return {
    ok: false,
    failure: { code, message: message ?? SAVE_MESSAGES[code] ?? "The plan could not be saved.", fields },
  };
}

/** The owner's plans and unsaved drafts; null when the request failed. */
export async function fetchWorkouts(): Promise<WorkoutList | null> {
  try {
    const response = await fetch("/api/v1/workouts", { cache: "no-store" });
    if (!response.ok) return null;
    return (await response.json()) as WorkoutList;
  } catch {
    return null;
  }
}

/** The saved state of a draft run; null when the request failed. */
export async function fetchSavedState(runId: string): Promise<SavedState | null> {
  try {
    const response = await fetch(
      `/api/v1/workouts?source_run_id=${encodeURIComponent(runId)}`,
      { cache: "no-store" },
    );
    if (!response.ok) return null;
    return (await response.json()) as SavedState;
  } catch {
    return null;
  }
}

/** Replaces a plan's tracker token: the old link stops working, the sessions are kept. */
export async function regenerateToken(planId: string): Promise<PlanOut | null> {
  try {
    const response = await fetch(`/api/v1/workouts/${encodeURIComponent(planId)}/token`, {
      method: "POST",
    });
    if (!response.ok) return null;
    return (await response.json()) as PlanOut;
  } catch {
    return null;
  }
}

// ---- Anonymous tracker (public API) ----

/** A logged set as the tracker sees it: nothing but the numbers. */
export type TrackerSet = {
  set_no: number;
  reps: number | null;
  seconds: number | null;
  load_kg: number | null;
};

/** What the tracker knows of one exercise: the plan, what is logged and the last session's set. */
export type TrackerExercise = {
  id: string;
  name: string;
  notes: string | null;
  kind: ExerciseKind;
  sets: number | null;
  reps_min: number | null;
  reps_max: number | null;
  seconds: number | null;
  load_kg: number | null;
  rest_s: number | null;
  logged: TrackerSet[];
  /** The prefill of the next set: the last set logged now, else the plan's values. */
  next: TrackerSet;
  last_time: TrackerSet | null;
};

export type TrackerState = {
  title: string;
  exercises: TrackerExercise[];
  /** The session in progress, if any. */
  session: { started_at: string } | null;
};

export type TrackerResult =
  | { ok: true; state: TrackerState }
  | { ok: false; code: string; message: string };

const TRACKER_MESSAGES: Record<string, string> = {
  not_found: "This link is no longer valid. Open a fresh link from your plans.",
  no_session: "This workout has ended. Start a new session to log sets.",
  csrf_failed: "This request was blocked. Reload the page and try again.",
  validation_error: "That set was not accepted. Check the values and try again.",
  bad_gateway: "The connection was interrupted. Try again.",
};

async function trackerRequest(path: string, init?: RequestInit): Promise<TrackerResult> {
  let response: Response;
  try {
    response = await fetch(path, { cache: "no-store", ...init });
  } catch {
    return { ok: false, code: "bad_gateway", message: TRACKER_MESSAGES.bad_gateway ?? "" };
  }
  if (response.ok) return { ok: true, state: (await response.json()) as TrackerState };
  const problem = (await response.json().catch(() => ({}))) as { code?: string };
  const code = problem.code ?? "unknown";
  return {
    ok: false,
    code,
    message: TRACKER_MESSAGES[code] ?? "The request could not be completed. Try again.",
  };
}

const trackerPath = (token: string) => `/api/v1/public/workouts/${encodeURIComponent(token)}`;

/** Start a session, or resume the one already in progress. */
export function startSession(token: string): Promise<TrackerResult> {
  return trackerRequest(`${trackerPath(token)}/session`, { method: "POST" });
}

/** Log one set of an exercise, in order. */
export function logSet(
  token: string,
  set: { exercise_id: string; set_no: number; reps?: number; seconds?: number; load_kg?: number },
): Promise<TrackerResult> {
  return trackerRequest(`${trackerPath(token)}/session/sets`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(set),
  });
}

/** Remove the most recently logged set of one exercise. */
export function undoLastSet(token: string, exerciseId: string): Promise<TrackerResult> {
  return trackerRequest(
    `${trackerPath(token)}/session/sets/last?exercise_id=${encodeURIComponent(exerciseId)}`,
    { method: "DELETE" },
  );
}

/** Complete the session in progress (or discard it when nothing was logged). */
export function finishSession(token: string): Promise<TrackerResult> {
  return trackerRequest(`${trackerPath(token)}/session/finish`, { method: "POST" });
}

// ---- Insights (signed-in API) ----

/** One session of an exercise's load progression: the heaviest added load of that session. */
export type SeriesPoint = { at: string; load_kg: number };

export type ExerciseSeries = { name_key: string; name: string; points: SeriesPoint[] };

export type BestLoad = {
  load_kg: number;
  reps: number | null;
  seconds: number | null;
  at: string;
};

export type OneRepMax = { load_kg: number; reps: number; value_kg: number; at: string };

export type LongestTime = { seconds: number; at: string };

/** An exercise's bests; each is null when the exercise has no set that earns it. */
export type RecordOut = {
  name_key: string;
  name: string;
  kind: ExerciseKind;
  best_load: BestLoad | null;
  estimated_1rm: OneRepMax | null;
  longest_time: LongestTime | null;
};

export type WeekOut = { week_start: string; sessions: number };

/** Planned versus done for one completed session. */
export type SessionAdherence = {
  session_id: string;
  plan_title: string;
  at: string;
  planned_sets: number;
  logged_sets: number;
  below_target: number;
};

/** Everything the insights area shows, computed by the backend on request. */
export type Insights = {
  series: ExerciseSeries[];
  records: RecordOut[];
  weeks: WeekOut[];
  sessions: SessionAdherence[];
};
