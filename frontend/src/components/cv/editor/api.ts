// Browser-side calls of the profile editing endpoints, through the same-origin proxy. The backend
// stays the only authority: these helpers shape requests and turn problem+json bodies into fields.

import {
  locationKey,
  type Draft,
  type EditorState,
  type Preview,
  type Problems,
  type RewriteTarget,
  type ServerProblem,
  type Snapshot,
  type SnapshotDetail,
} from "./types";

type ProblemBody = {
  code?: string;
  title?: string;
  detail?: string;
  version?: string;
  problems?: ServerProblem[];
  errors?: ServerProblem[];
};

export type ApiResult<T> =
  | { ok: true; data: T }
  | {
      ok: false;
      code: string;
      message: string;
      problems: Problems;
      /** Problems without a field path (shown above the form). */
      general: string[];
      /** The version the file has now, on `profile_conflict`. */
      version: string | null;
    };

const COPY: Record<string, string> = {
  profile_conflict: "The profile changed on disk since you opened this page. Reload to get the latest version.",
  profile_read_only: "This profile cannot be edited.",
  profile_invalid: "Fix the highlighted fields, then preview again.",
  profile_unreadable: "The profile file on disk cannot be read. Check the file, then reload.",
  profile_write_failed: "The profile file could not be written. Try again.",
  profile_merge_failed: "The edit could not be merged into the profile file. Nothing was saved.",
  profile_read_failed: "The profile could not be read. Reload the page and try again.",
  snapshot_not_found: "That snapshot is no longer in the history. Reload the page.",
  snapshot_invalid: "The snapshot does not match the current schema. Nothing was restored.",
  forbidden: "Editing the profile is limited to administrators.",
  not_found: "No editable profile is configured.",
  not_authenticated: "Your session has expired. Sign in again to continue.",
  csrf_failed: "This request was blocked. Reload the page and try again.",
  validation_error: "The request could not be accepted. Reload the page and try again.",
  insufficient_credits: "You don't have enough credits for a rewrite. Top up on the Account page, then try again.",
  run_in_progress: "Another run is still in progress. Wait for it to finish, then try again. Nothing was charged.",
  invalid_target: "That item is no longer in the saved profile. Reload the editor.",
};

/** Strip the FastAPI envelope (`body`, `draft`) so paths match the draft's field paths. */
function normaliseLoc(loc: (string | number)[]): (string | number)[] {
  let start = 0;
  if (loc[start] === "body") start += 1;
  if (loc[start] === "draft") start += 1;
  return loc.slice(start);
}

async function request<T>(path: string, init: RequestInit): Promise<ApiResult<T>> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      cache: "no-store",
      headers: { "content-type": "application/json", accept: "application/json" },
    });
  } catch {
    return failure("bad_gateway", {}, []);
  }
  if (response.ok) return { ok: true, data: (await response.json()) as T };

  const body: ProblemBody = await response.json().catch(() => ({}));
  const code = body.code ?? "unknown";
  const problems: Problems = {};
  const general: string[] = [];
  for (const problem of body.problems ?? body.errors ?? []) {
    const loc = normaliseLoc(problem.loc);
    if (loc.length === 0) {
      general.push(problem.msg);
      continue;
    }
    const key = locationKey(...loc);
    problems[key] = problems[key] ? `${problems[key]}; ${problem.msg}` : problem.msg;
  }

  let message = COPY[code] ?? "The request could not be completed. Try again.";
  if (code === "profile_unreadable" && body.detail) message = `${COPY[code]} (${body.detail})`;
  if ((code === "profile_invalid" || code === "snapshot_invalid") && general.length === 0) {
    message = COPY[code] ?? message;
  }
  return {
    ok: false,
    code,
    message,
    problems,
    general,
    version: typeof body.version === "string" ? body.version : null,
  };
}

function failure(
  code: string,
  problems: Problems,
  general: string[],
): Extract<ApiResult<never>, { ok: false }> {
  return {
    ok: false,
    code,
    message:
      code === "bad_gateway"
        ? "The service is unavailable right now. Try again in a moment."
        : (COPY[code] ?? "The request could not be completed. Try again."),
    problems,
    general,
    version: null,
  };
}

/** `POST /api/v1/cv/preview`: render the CV of the draft and list its changes; writes nothing. */
export const previewDraft = (draft: Draft) =>
  request<Preview>("/api/v1/cv/preview", {
    method: "POST",
    body: JSON.stringify({ draft }),
  });

/** `GET /api/v1/profile/edit`: the saved profile as a draft, with its ids and version. */
export const editorState = () => request<EditorState>("/api/v1/profile/edit", { method: "GET" });

/** `PUT /api/v1/profile`: save the draft over the file, if it is still `baseVersion`. */
export const saveDraft = (baseVersion: string, draft: Draft) =>
  request<{ version: string }>("/api/v1/profile", {
    method: "PUT",
    body: JSON.stringify({ base_version: baseVersion, draft }),
  });

/** `POST /api/v1/profile/proposals`: start one rewrite run of the `cv-editor` agent (202). */
export const startProposal = (target: RewriteTarget, instruction: string | null, baseVersion: string) =>
  request<{ run_id: string; conversation_id: string }>("/api/v1/profile/proposals", {
    method: "POST",
    body: JSON.stringify({ target, instruction, base_version: baseVersion }),
  });

export type RunStatus = "running" | "rendering" | "succeeded" | "failed";

export type RunInfo = { status: RunStatus; error_code: string | null };

/** `GET /api/v1/runs/{id}`: the run's status; null when the request failed (poll again). */
export async function fetchRun(runId: string): Promise<RunInfo | null> {
  try {
    const response = await fetch(`/api/v1/runs/${runId}`, {
      cache: "no-store",
      headers: { accept: "application/json" },
    });
    if (!response.ok) return response.status === 404 ? { status: "failed", error_code: "not_found" } : null;
    const body = (await response.json()) as { status?: RunStatus; error_code?: string | null };
    if (!body.status) return null;
    return { status: body.status, error_code: body.error_code ?? null };
  } catch {
    return null;
  }
}

/** One stored message of a conversation; only the parts the editor reads are typed. */
export type StoredPart = {
  type: string;
  text?: string;
  data?: unknown;
};

export type ConversationMessages = {
  messages: { id: string; role: "user" | "assistant"; run_id: string | null; parts: StoredPart[] }[];
};

/** `GET /api/v1/conversations/{id}`: the hidden conversation's persisted messages. */
export async function fetchConversation(conversationId: string): Promise<ConversationMessages | null> {
  try {
    const response = await fetch(`/api/v1/conversations/${conversationId}`, {
      cache: "no-store",
      headers: { accept: "application/json" },
    });
    if (!response.ok) return null;
    return (await response.json()) as ConversationMessages;
  } catch {
    return null;
  }
}

/** `GET /api/v1/profile/history`: every stored snapshot, newest first. */
export const historyList = () =>
  request<{ history: Snapshot[] }>("/api/v1/profile/history", { method: "GET" });

/** `GET /api/v1/profile/history/{id}`: one snapshot with its diff against the current profile. */
export const snapshotDetail = (snapshotId: string) =>
  request<SnapshotDetail>(`/api/v1/profile/history/${encodeURIComponent(snapshotId)}`, {
    method: "GET",
  });

/** `POST /api/v1/profile/restore`: save a snapshot as the new profile content. */
export const restoreSnapshot = (baseVersion: string, snapshotId: string) =>
  request<{ version: string }>("/api/v1/profile/restore", {
    method: "POST",
    body: JSON.stringify({ base_version: baseVersion, snapshot_id: snapshotId }),
  });
