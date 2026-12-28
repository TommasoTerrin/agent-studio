# Agent Studio — Architecture

This document describes the system as designed for the first release. *Why* decisions were
made lives in [`docs/adr/`](adr/); *what* the system must do lives in
[`openspec/specs/`](../openspec/specs/) (and in-flight changes in `openspec/changes/`).

## 1. System context (C4 level 1)

```mermaid
C4Context
  title Agent Studio — System context
  Person(user, "User", "Recruiter, hiring manager or the candidate; registers and runs agents")
  Person(admin, "Admin", "Operator who grants credits")
  System(studio, "Agent Studio", "Web app to run AI agents: Job Screening, Workout")
  System_Ext(llm, "LLM provider", "Any OpenAI-compatible endpoint (e.g. OrcaRouter)")
  System_Ext(logfire, "Pydantic Logfire", "Traces, logs, eval results (optional)")
  Rel(user, studio, "Uses", "HTTPS")
  Rel(admin, studio, "Grants credits", "HTTPS / CLI")
  Rel(studio, llm, "Model requests", "HTTPS")
  Rel(studio, logfire, "OTel telemetry", "HTTPS")
```

## 2. Containers (C4 level 2)

```mermaid
C4Container
  title Agent Studio — Containers (docker compose)
  Person(user, "User")
  System_Boundary(s, "Agent Studio") {
    Container(web, "frontend", "Next.js 16, React 19, AI SDK 7", "UI; proxies /api/* to backend; no business logic")
    Container(api, "backend", "FastAPI, Pydantic AI, SQLAlchemy", "Auth, credits, conversations, runs, artifacts, agents")
    ContainerDb(db, "postgres", "PostgreSQL 17", "Users, wallets, ledger, conversations, messages, runs, artifact metadata, workout plans and sessions")
    Container(vol, "artifacts volume", "Docker volume", "Generated HTML documents")
  }
  System_Ext(llm, "OpenAI-compatible endpoint (e.g. OrcaRouter)")
  System_Ext(logfire, "Logfire")
  Rel(user, web, "HTTPS (cookies, SSE)")
  Rel(web, api, "HTTP /api/v1/* (internal network)")
  Rel(api, db, "asyncpg")
  Rel(api, vol, "read/write files")
  Rel(api, llm, "Pydantic AI")
  Rel(api, logfire, "OTel (if token)")
```

Only `frontend` is exposed publicly in production; `backend` and `postgres` stay on the
internal network (ADR 0005).

## 3. Backend modules

```
backend/app/
  core/        settings (pydantic-settings), security (argon2, JWT), errors (problem+json), telemetry
  db/          async engine, session dependency, Alembic env
  models/      SQLAlchemy models: User, CreditWallet, CreditTransaction, Conversation,
               Message, AgentRun, Artifact, WorkoutPlan, WorkoutExercise, WorkoutSession, WorkoutSet
  api/v1/      thin routers: auth, me, credits, admin, agents, conversations, runs, artifacts,
               workouts (owner), public_workouts (tracker link), health
  modules/
    auth/          registration, login, current user, admin bootstrap CLI
    credits/       CreditService: grant, top_up, debit_for_run, refund_run, balance, history
    conversations/ ConversationService: create, list, get (owner-scoped), append messages, apply_first_title
    runs/          RunService (lifecycle + credits), RunExecutor (background tasks, event channels),
                   stream encoder (UI Message Stream v1), stale-run recovery
    artifacts/     ArtifactStorage protocol + LocalArtifactStorage, ArtifactService
    workouts/      WorkoutService (save a draft as an immutable plan, list plans and unsaved drafts,
                   saved state of a draft run, regenerate the tracker token),
                   TrackerService (public tracker: session lifecycle, ordered sets, undo, finish),
                   InsightsService (load series, records, weekly frequency, adherence, computed
                   from the owner's completed sessions on request and never stored)
  agents/
    registry.py      AgentDefinition contract + registry (id → definition), AgentArtifact, DataPart, SourceRun
    run_errors.py    shared error mapping of model failures (timeout, refusal, provider, invalid output)
    model_factory.py settings → Pydantic AI model, model settings and output mode (native|prompted
                     from the model profile); only module that imports a provider SDK
    screening/       inputs.py (Posting, ScreeningInput, TailorInput, RenderCvInput and their)
                     (discriminated union), schemas.py (PostingAnalysis, GroundedPosting,
                     ScreeningResult), text.py, keywords.py, scoring.py (score, ground_posting, rank),
                     prompt.py + instructions.md (tag-delimited untrusted blocks), agent.py
                     (Pydantic AI agent + output validator), runner.py (one model call per posting,
                     bounded concurrency, one timeout), offline.py (deterministic analysis for
                     AGENT_MODEL=test), render.py + templates/ (Jinja2 report + CSS),
                     definition.py (JobScreeningAgent: screen, tailor, render_cv)
    workout/         inputs.py (DraftInput: one description), schemas.py (WorkoutDraft and limits),
                     missing.py (required values the description left out), prompt.py +
                     instructions.md (delimited untrusted description), agent.py + runner.py (one
                     model call, repair retries on schema errors), offline.py (deterministic draft
                     for AGENT_MODEL=test), definition.py (WorkoutAgent)
    screening/tailoring/  schemas.py (TailorOutput, SummaryProposal, TailoredCv), grounding.py (evidence
                     ids, requirement refs, length and headline checks), prompt.py + instructions.md,
                     agent.py (grounding validator, bounded retries), runner.py (one model call +
                     timeout), offline.py (deterministic proposal for AGENT_MODEL=test)
  evals/ (top-level backend/evals)  Pydantic Evals dataset, evaluators, runner
```

Dependency rule: `api → modules → models/agents`; `agents` never import `modules`.

### Agent contract

```python
class AgentDefinition(Protocol):
    id: str                      # "job-screening"
    name: str
    description: str
    credit_cost: int             # per unit (screening group)
    cost_unit_size: int          # e.g. 3 postings per unit
    action_costs: Mapping[str, int]    # e.g. {"tailor": 1, "render_cv": 0} for the input schema
    input_model: type[BaseModel]       # discriminated union: screen | tailor | render_cv
    def credit_cost_for(self, input: BaseModel) -> int: ...   # per kind
    def conversation_title(self, input: BaseModel) -> str: ...  # e.g. "Screening · 3 postings"
    def source_run_id(self, input: BaseModel) -> uuid.UUID | None: ...
    def check_source(self, input: BaseModel, source: SourceRun) -> None: ...  # else InvalidSourceRun
    def requires_admin(self, input: BaseModel) -> bool: ...
    async def execute(self, input, ctx: AgentRunContext) -> AgentResult: ...

# AgentResult = structured output (BaseModel) + model_name + usage + summary text
#               + optional AgentArtifact(data, mime, title, filename_hint)
#               + DataPart(name, data) parts published as `data-<name>` message parts;
#               ctx.emit(...) publishes progress events; ctx.source is the resolved SourceRun
```

`RunService` knows nothing about screening: it validates input with the `input_model` union (stripping
the kind tag from validation error `loc`s), resolves `source_run_id` to a `SourceRun` of the same owner
and conversation (404 `source_run_not_found` if absent, 422 `invalid_source_run` when
`check_source` rejects it), rejects non-admins when `requires_admin` is true (404), debits
`agent.credit_cost_for(input)`, titles the conversation with `agent.conversation_title(input)`, calls
`execute`, stores the optional artifact under a slug of `AgentArtifact.filename_hint` and persists the
message parts in order: text, `data-<name>` parts (`data-screening` with run id, postings index, name,
score and rank; `data-summary-proposal` with the grounded proposal and run id), then `data-artifact`.
A run whose cost is 0 writes no ledger entry and its failure mentions no refund; a charged run is
refunded once (idempotent) when it fails.

The screening agent computes the score, the keyword coverage and the ranking in code; the model only
classifies requirements and cites profile evidence and posting quotes. For a tailor request the agent
reuses the posting text and grounded requirements stored by the source screening (no re-screening):
the model proposes a headline and 2–6 sentences, each citing profile evidence ids and requirement
refs, and `tailoring/grounding.py` checks evidence ids, requirement refs, the 60–90-word / 650-char
summary length and the approved headline option, sending violations back to the model for at most 2
retries before failing with `agent_output_invalid`. A Create CV request (`render_cv`, zero cost, no
model call) renders the profile's two-page CV with the submitted summary and approved headline and
stores it as a printable HTML artifact titled `CV · <posting label>`; with a profile that is neither
synthetic nor public it is admin-only, following the `GET /cv` visibility rule.

### Workout agent and workout domain

The Workout agent is pure AI: text in, a draft out. `WorkoutAgent.execute` returns a
`data-workout-draft` part (`run_id`, `draft`, `missing`, `remarks`) instead of an artifact; the draft
carries a title, 1-20 exercises (name, kind `reps`|`time`, sets, reps or seconds, optional load and
rest, notes) and remarks, and never invents a value the description did not give (`missing` names it).
The agent costs `CREDITS_WORKOUT_DRAFT_COST` per run through the ordinary run lifecycle.

Saving is a service endpoint, not a run: `POST /api/v1/workouts` takes the draft run id and the
possibly edited plan, costs nothing, calls no model, re-validates every value with the draft limits
and the draft's exercise list (same count, kinds and order) and stores an immutable `WorkoutPlan`
with a random 256-bit tracker token. Saving the same draft run again returns the existing plan (200)
and applies nothing. A plan has no edit endpoint (PUT/PATCH answer 405): changing it means drafting a
new one. Each exercise stores `name_key` (normalized name) so insights group across plans.

The tracker (`/api/v1/public/workouts/<token>`, page `/w/<token>`) is anonymous by design: the token
is the only credential and the page sits outside the signed-in shell. Public reads return only the
title, the exercises (with logged sets, prefill and the last session's set) and the session state;
every write returns the full state again. At most one session is `in_progress` per plan (partial
unique index); starting a session resumes the one in progress or opens a new one, and a session left
open for 24 hours is closed when next read. Sets are logged in order per exercise, can be undone one
at a time, and store only numbers. No owner id, email, plan id or other plan ever leaves the public
routes.

Insights (`GET /api/v1/workouts/insights`) are computed per request in SQL for the signed-in owner
only: heaviest added load per exercise (`name_key`, displayed with the most recent spelling) per
completed session, records (heaviest load; Epley estimate `load x (1 + reps / 30)` restricted to
sets of at most 12 reps; longest time), completed sessions per ISO week for the last 12 weeks
including zero weeks, and planned versus done per session. Sets of a session still in progress are
ignored, and sets without load produce neither a chart point nor a record.

## 4. Data model

```mermaid
erDiagram
  users ||--|| credit_wallets : has
  users ||--o{ credit_transactions : "ledger"
  users ||--o{ conversations : owns
  conversations ||--o{ messages : contains
  conversations ||--o{ agent_runs : "has runs"
  agent_runs ||--o| artifacts : produces
  agent_runs ||--o{ credit_transactions : "debit/refund"
  users ||--o{ workout_plans : owns
  workout_plans ||--o{ workout_exercises : has
  workout_plans ||--o{ workout_sessions : tracks
  workout_sessions ||--o{ workout_sets : logs
  workout_exercises ||--o{ workout_sets : "logged as"
  users {
    uuid id PK
    citext email UK
    text password_hash
    text role "user|admin"
    bool is_active
  }
  credit_wallets { uuid user_id PK
    int balance "CHECK >= 0" }
  credit_transactions {
    uuid id PK
    text type "signup_grant|admin_grant|run_debit|run_refund|self_topup"
    int amount "signed"
    int balance_after
    uuid run_id FK
    text idempotency_key UK
  }
  conversations { uuid id PK
    uuid user_id FK
    text agent_id
    text title }
  messages { uuid id PK
    uuid conversation_id FK
    int seq "UK(conversation_id, seq)"
    text role
    jsonb parts
    uuid run_id FK }
  agent_runs {
    uuid id PK
    uuid user_id FK
    uuid conversation_id FK
    text agent_id
    text status "pending|running|succeeded|failed"
    jsonb input
    jsonb output
    text model
    jsonb usage
    jsonb error
  }
  artifacts { uuid id PK
    uuid user_id FK
    uuid run_id FK UK
    text storage_key
    text mime_type
    int size_bytes
    text sha256 }
  workout_plans { uuid id PK
    uuid user_id FK
    uuid source_run_id FK UK "one plan per draft run"
    text title
    text token UK "tracker secret" }
  workout_exercises {
    uuid id PK
    uuid plan_id FK
    int position "UK(plan_id, position)"
    text name
    text name_key "normalized name"
    text kind "reps|time"
    int sets
    int reps_min
    int reps_max
    int seconds
    numeric load_kg
    int rest_s }
  workout_sessions { uuid id PK
    uuid plan_id FK
    text status "in_progress|completed"
    timestamptz started_at
    timestamptz ended_at }
  workout_sets { uuid id PK
    uuid session_id FK
    uuid exercise_id FK
    int set_no "UK(session_id, exercise_id, set_no)"
    int reps
    int seconds
    numeric load_kg
    timestamptz logged_at }
```

All IDs are server-generated UUIDs (v7 where available). Timestamps are `timestamptz`.

## 5. Run lifecycle

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser (useChat)
  participant N as Next.js /api proxy
  participant A as FastAPI
  participant DB as PostgreSQL
  participant X as RunExecutor task
  participant M as Model (OpenAI-compatible endpoint)
  B->>N: POST /api/conversations/{id}/messages (input: postings + context)
  N->>A: forward (cookie, Origin)
  A->>A: auth, CSRF Origin check, validate input, ownership
  A->>DB: TX: insert run(running) + user message, conditional wallet debit, ledger row
  alt insufficient credits / active run
    A-->>B: 402 / 409 problem+json (nothing persisted)
  end
  A->>X: start task(run_id)
  A-->>B: 200 text/event-stream (subscribe to run channel)
  X->>M: Pydantic AI run (NativeOutput or prompted, grounding validator)
  M-->>X: partial output
  X-->>B: text-delta / data-run progress (via channel)
  alt success
    X->>X: render HTML (Jinja2), write file
    X->>DB: TX: run succeeded + output + usage, artifact row, assistant message
    X-->>B: data-artifact, finish, [DONE]
  else failure (model error, validation exhausted, timeout)
    X->>DB: TX: run failed + error, refund (idempotent), assistant error message
    X-->>B: error, finish, [DONE]
  end
```

Crash safety: on startup, runs still `pending`/`running` are marked `failed` and refunded.

Workout drafts follow the same lifecycle with no artifact: the `data-workout-draft` part carries the
draft, and the chat card edits it locally before calling the save endpoint (which creates no run).

## 6. Security model (summary)

- Passwords: Argon2id. Sessions: short-lived HS256 JWT in an `HttpOnly; SameSite=Lax`
  cookie (`Secure` in production). No token is readable by JavaScript.
- CSRF: SameSite cookie + `Origin` must equal `APP_BASE_URL` on unsafe methods.
- Authorization: every query on user-owned rows filters by `user_id`; foreign resources
  return **404** (no existence leak). Admin endpoints require `role=admin`.
- Untrusted content: posting text is passed to the model as delimited data; the agent's
  instructions state it cannot change behavior. Model output is never rendered as raw HTML:
  Jinja2 autoescaping; artifacts are served with a CSP that forbids scripts and previewed in
  a sandboxed iframe.
- Telemetry: prompts and outputs are excluded from traces by default
  (`LOGFIRE_INCLUDE_CONTENT=false`); passwords, cookies and tokens are never logged. The workout
  description, draft, exercise names and logged values are never logged either.
- Tracker link (anonymous write route): a random token of at least 256 bits is the only credential
  and is chosen so a phone without a session can use it. `/w/<token>` sits outside the signed-in
  shell; public responses contain the plan title, exercises and session state only (no owner, no
  plan id, no other plan, no insights). Unknown or revoked tokens answer 404 like any foreign
  resource; unsafe methods still require the `Origin` check and the payload limits of the public
  schemas; sets must belong to the session's plan (foreign exercises answer 404). The owner can
  replace the token at any time (old link 404, sessions kept). Insights are owner-only
  (`/api/v1/workouts/insights`, signed-in). Rate limiting on the public route is deferred to
  `production-hardening`.

## 7. Frontend

Next.js 16 (App Router, `output: "standalone"`), React 19, Tailwind CSS v4, shadcn/ui and the
shadcn AI Elements patterns, AI SDK 7 `useChat` with a `DefaultChatTransport` pointed at the
same-origin proxy. Selected UI pieces are adapted from
[vercel/chatbot](https://github.com/vercel/chatbot) (Apache-2.0, attribution kept in
`frontend/THIRD_PARTY_NOTICES.md`); its Auth.js, Drizzle/Neon, Blob and AI Gateway
integrations are not used.

Workout routes: `/workouts` (server component: plans with their link and the copy and link
replacement actions, unsaved drafts, insights charts built with the shadcn Chart component over
Recharts, each with a text alternative, records, adherence), `/workouts/new` (description form priced
from the agent's input schema), `/workouts/c/[id]` (`useChat` + `DefaultChatTransport` and the
editable draft card; `/c/[id]` redirects workout conversations here and the screening sidebar
excludes them until `agent-hub` unifies the workspaces), and `/w/[token]` (anonymous, mobile-first
tracker outside the `(app)` group, fetched without the session cookie).
