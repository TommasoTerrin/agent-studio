# Design: workout-tracker

## Context

References: ADR 0001 (modular monolith), ADR 0003 (PostgreSQL only), ADR 0004 (credits through
`CreditService`), ADR 0005 (same-origin topology and run streaming), ADR 0006 (personal tool, single
owner), ADR 0008 (model factory). Motivation: proposal.md; behavior: the specs of this change.

Facts checked in the code:
- Agents implement `AgentDefinition` in `app/agents/registry.py` and are registered in `main.py`.
- Screening's `render_cv` is itself a zero-cost **run** (a `kind` in a discriminated input union with
  `source_run_id`). `RunService.complete_success` persists only `result.artifact` and `result.parts`; it
  has no hook to write domain rows.
- `agent_runs` stores `agent_id`, `status`, `input` and `output` as JSONB, and is owner-scoped.
- `CsrfOriginMiddleware` checks `Origin`/`Referer` on every unsafe `/api/v1/` request, signed-in or not.
- The proxy forwards `x-forwarded-for` and warns that it is client-controlled.
- The chat UI is coupled to screening: `PhaseKind`, `RunInput`, `messageKind` and the `"screen"` fallbacks
  in `message-parts.tsx`, `chat-view.tsx` and `studio.ts`; `/c/new` looks up `job-screening`.
- On `feat/cv-editing`, `conversations/service.py` already excludes `HIDDEN_AGENTS` from the list, and
  `registry.py` gains `HIDDEN_AGENTS`.

## Goals / Non-Goals

**Goals:** keep `agents/workout` pure AI (text in, draft out); own the whole workout domain in
`modules/workouts`; touch shared files only additively; leave the screening chat untouched so the
`agent-hub` change can unify it later without conflict.

**Non-Goals:** a generic "proposal → confirm" framework, a generic per-agent message renderer, rate
limiting, a new ADR (scope stays inside ADR 0006 as a personal tool; see Risks).

## Decisions

### 1. Save is a service endpoint, not a run
`POST /api/v1/workouts {draft_run_id, plan}` in `modules/workouts` loads the run through the runs module
(owner-filtered), checks `agent_id == "workout"`, `status == succeeded`, then validates the submitted
plan against the stored draft output, and inserts the plan in one transaction.
- *Alternative:* a `save` run kind with `source_run_id` like `render_cv`. Rejected: an agent cannot
  import `modules/`, so it would need a domain-write hook in `RunService.complete_success`, a shared file
  also touched by `cv-editing`. The endpoint keeps the link to the draft (`source_run_id` column, unique)
  and mirrors cv-editing, where the agent proposes and a service endpoint saves.
- Idempotency: `UNIQUE(source_run_id)`. On conflict, return 200 with the existing plan.
- Structural check: same number of exercises, same `kind` in the same position as the draft. Names, notes
  and numbers are free within limits (spec `workout-plans`).

### 2. Agent package `app/agents/workout/`
One `draft` input `{kind: "draft", description: str(1..4000)}`, kept as a discriminated model so later
kinds stay additive. Pydantic AI agent through `model_factory` with a structured output type
(`WorkoutDraft`). Every value is nullable; the instructions forbid invented values and ask for short
names in the user's own language and spelling. The model also returns `is_workout: bool`;
`False` raises `AgentExecutionError("not_a_workout")`, so the existing failure path refunds.
`compute_missing(draft)` is deterministic code in the agent package. `execute()` returns
`AgentResult(output=draft, parts=[DataPart("workout-draft", {run_id, draft, missing, remarks})])`, no
artifact. The description is wrapped in delimiters as data (same approach as screening postings).
`credit_cost_for` returns `CREDITS_WORKOUT_DRAFT_COST`; `action_costs` is empty;
`conversation_title` follows the spec. Tests use `FunctionModel`/`TestModel` only.

### 3. Data model (`modules/workouts`, one migration, `workout_` prefix, default schema)
```
workout_plans      id, user_id FK, source_run_id FK agent_runs UNIQUE, title, token UNIQUE,
                   created_at
workout_exercises  id, plan_id FK, position, name, name_key, notes, kind,
                   sets, reps_min, reps_max, seconds, load_kg NUMERIC(5,2) NULL, rest_s
workout_sessions   id, plan_id FK, started_at, ended_at NULL, status in_progress|completed
                   partial UNIQUE(plan_id) WHERE status = 'in_progress'
workout_sets       id, session_id FK, exercise_id FK, set_no, reps NULL, seconds NULL,
                   load_kg NULL, logged_at;  UNIQUE(session_id, exercise_id, set_no)
```
- A dedicated PostgreSQL schema was considered and rejected: Alembic and `alembic check` handle one
  schema simply, and the prefix gives the same separation.
- `name_key` = casefold, stripped, inner whitespace collapsed (spec `workout-insights`).
- `load_kg` NULL means no added load; it is never 0 by default.
- The partial unique index enforces one session in progress (start is `INSERT ... ON CONFLICT` and
  return the existing one). `UNIQUE(session, exercise, set_no)` plus "previous set exists" in the
  service enforces order.
- Stale sessions are closed lazily when the tracker state is read (no background job): older than 24 h
  means completed if it has sets, otherwise deleted. Finishing an empty session deletes it.

### 4. Token
`secrets.token_urlsafe(32)` (256 bits), stored in plain text: it is a share link, shown again to the
owner; hashing would force show-once. Regenerate = new token in place. Lookups use the unique index; an
unknown token gives the same 404 body as a revoked one.

### 5. API layout
- Signed-in (`/api/v1/workouts`, owner-filtered, 404 for foreign ids): `POST` save, `GET` list (plans
  plus unsaved drafts), `GET ?source_run_id=` saved state of a draft, `POST /{id}/token` regenerate,
  `GET /insights`.
- Anonymous (`/api/v1/public/workouts/{token}`): `GET` state (plan, session in progress, "last time"),
  `POST /session` start or resume, `POST /session/sets` log, `DELETE /session/sets/last?exercise_id=`
  undo, `POST /session/finish`. The token is the only credential; no cookie is read. Response models
  are explicit and never include `user_id`, email or other plans.
- Unsaved drafts are found by `modules/workouts` through the conversations/runs services: workout runs
  that succeeded and have no plan. No new endpoint on the conversations module.

### 6. Insights are computed in SQL on request
Max load per `name_key` per session, records (max load with its reps; Epley only for reps ≤ 12; longest
time), sessions per ISO week for 12 weeks (generated series to keep zero weeks), adherence per session.
Plain aggregate queries in `modules/workouts`; at personal-tool volumes no caching or materialization
is needed. The frontend draws what the API returns and computes nothing.

### 7. Frontend routes and reuse
```
(app)/workouts/page.tsx          plans + drafts + insights   (server component, backendGet)
(app)/workouts/new/page.tsx      description form -> createConversation("workout") + first message
(app)/workouts/c/[id]/page.tsx   WorkoutChat: useChat + DefaultChatTransport, WorkoutDraftCard
w/[token]/page.tsx               tracker, outside (app): no session required, no app shell
```
Reused without changes: `conversation.tsx`, `message.tsx` (`Message`, `MessageContent`,
`MessageResponse`), `ui/*`, `createConversation`, `describeRunError`. Workout types live in
`lib/workouts.ts`. Not touched: `chat-view.tsx`, `message-parts.tsx`, `RunInput` in `studio.ts`.
Two small hooks only: `c/layout.tsx` passes `exclude_agent_id=workout`; `c/[id]/page.tsx` redirects when
`conversation.agent_id === "workout"`.

**Interim until `agent-hub`.** These two hooks and the separate `/workouts/c/[id]` chat are a bridge:
today the screening chat is the only workspace, so every other agent must be kept out of it. The
`agent-hub` change will introduce a workspace per agent and a general layer that decides which agent's
conversations a workspace lists and which component renders them. When it lands, the sidebar filter and
the `/c/[id]` redirect are replaced by that layer, and `/workouts/c/[id]` becomes a redirect to the
unified conversation URL so saved links keep working. The `exclude_agent_id` API parameter is generic
and may stay, or be replaced by whatever filter the hub adopts.

### 8. Charts
Decided with the owner before implementation: the **shadcn/ui Chart component**, which wraps
**Recharts**. The frontend already uses shadcn/ui (`frontend/components.json`), and the Chart component
takes its colors from the same CSS variables, so the charts follow the visual identity without custom
styling. It adds one dependency (`recharts`), loaded only by `/workouts`.
- *Alternative:* hand-written SVG. No dependency, but tooltips, axes and responsive sizing would be
  written and maintained by hand, and the owner asked for a more polished look.
- *Alternative:* other chart libraries. They would sit outside the shadcn conventions already in use.
- If `recharts` turns out to be incompatible with React 19.3 / Next 16.5, the implementation stops and
  the owner decides; there is no silent fallback.
- No ADR: chart libraries are not on the excluded list. Every chart keeps a text alternative.

### 9. Settings
`credits_workout_draft_cost: int = Field(default=1, ge=1)` → `CREDITS_WORKOUT_DRAFT_COST` in
`.env.example` in the same commit (enforced by the existing test). Tracker UI copy in English, like the
rest of the app.

## Risks / Trade-offs

- [Scope vs ADR 0006, which says "job-application kit"] → the workout tool is framed as a second
  personal tool for the same owner; no sharing, no multi-user. Opening the product to other people needs
  a new ADR or a separate project (decided with the owner).
- [Anonymous write API without rate limiting] → not deployed (ADR 0007); 256-bit tokens, Origin check,
  payload limits and owner-free responses; rate limiting is deferred to `production-hardening`, which
  needs a trustworthy client IP first.
- [Exercise names split the charts ("Bench press" vs "Panca piana")] → instructions keep the user's
  spelling; names are editable before saving; a canonical catalogue is out of v1.
- [Save is not a chat message] → the card queries the saved state on load (`GET ?source_run_id=`).
- [Parallel work with `cv-editing`] → both branches live in the same folder and share the compose
  stack and the test database: switch branches only with a clean tree, run `alembic upgrade head` after
  each switch, and never run both branches' integration tests at the same time.
  Expected conflicts: `main.py` (one more `register`), `settings.py` and `.env.example` (append only),
  `conversations/service.py` (`HIDDEN_AGENTS` exclusion vs `exclude_agent_id`: same query; rebase on
  `main` after `cv-editing` merges, before task 6.1), docs. If both changes add Alembic revisions from
  the same head, the second to merge adds `alembic merge heads` and verifies with `alembic check`.

## Migration Plan

One additive Alembic revision (four new tables, no change to existing ones). Rollback: `alembic
downgrade -1` drops the workout tables; agent runs and conversations of the `workout` agent remain and
are readable as conversations of a retired agent if the agent is unregistered.
