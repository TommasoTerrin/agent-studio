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
  System(studio, "Agent Studio", "Web app to run AI agents; its agent: Job Screening")
  System_Ext(anthropic, "Anthropic API", "LLM provider (default; pluggable)")
  System_Ext(logfire, "Pydantic Logfire", "Traces, logs, eval results (optional)")
  Rel(user, studio, "Uses", "HTTPS")
  Rel(admin, studio, "Grants credits", "HTTPS / CLI")
  Rel(studio, anthropic, "Model requests", "HTTPS")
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
    ContainerDb(db, "postgres", "PostgreSQL 17", "Users, wallets, ledger, conversations, messages, runs, artifact metadata")
    Container(vol, "artifacts volume", "Docker volume", "Generated HTML documents")
  }
  System_Ext(anthropic, "Anthropic API")
  System_Ext(logfire, "Logfire")
  Rel(user, web, "HTTPS (cookies, SSE)")
  Rel(web, api, "HTTP /api/v1/* (internal network)")
  Rel(api, db, "asyncpg")
  Rel(api, vol, "read/write files")
  Rel(api, anthropic, "Pydantic AI")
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
               Message, AgentRun, Artifact
  api/v1/      thin routers: auth, me, credits, admin, agents, conversations, runs, artifacts, health
  modules/
    auth/          registration, login, current user, admin bootstrap CLI
    credits/       CreditService: grant, top_up, debit_for_run, refund_run, balance, history
    conversations/ ConversationService: create, list, get (owner-scoped), append messages, apply_first_title
    runs/          RunService (lifecycle + credits), RunExecutor (background tasks, event channels),
                   stream encoder (UI Message Stream v1), stale-run recovery
    artifacts/     ArtifactStorage protocol + LocalArtifactStorage, ArtifactService
  agents/
    registry.py      AgentDefinition contract + registry (id → definition)
    model_factory.py settings → Pydantic AI model + provider-specific settings (provider plumbing only)
    screening/       schemas.py (Posting, ScreeningInput, PostingAnalysis, ScreeningResult), text.py,
                     keywords.py, scoring.py (score, ground_posting, rank), prompt.py + instructions.md
                     (tag-delimited untrusted blocks), agent.py (Pydantic AI agent + output validator),
                     runner.py (one model call per posting, bounded concurrency, one timeout),
                     offline.py (deterministic analysis for AGENT_MODEL=test),
                     render.py + templates/ (Jinja2 report + CSS), definition.py (JobScreeningAgent)
  evals/ (top-level backend/evals)  Pydantic Evals dataset, evaluators, runner
```

Dependency rule: `api → modules → models/agents`; `agents` never import `modules`.

### Agent contract

```python
class AgentDefinition(Protocol):
    id: str                      # "job-screening"
    name: str
    description: str
    credit_cost: int             # per unit
    cost_unit_size: int          # e.g. 3 postings per unit
    input_model: type[BaseModel]       # validated request payload (ScreeningInput)
    def credit_cost_for(self, input: BaseModel) -> int: ...   # ceil(n / unit) * credit_cost
    def conversation_title(self, input: BaseModel) -> str: ...  # e.g. "Screening · 3 postings"
    async def execute(self, input, ctx: AgentRunContext) -> AgentResult: ...
    # AgentResult = structured output (BaseModel) + rendered artifact (bytes, mime, title)
    #               + filename_hint + usage/model metadata; ctx.emit(...) publishes progress events
```

`RunService` knows nothing about screening: it validates input with `input_model`,
debits `agent.credit_cost_for(input)`, titles the conversation with `agent.conversation_title(input)`,
calls `execute`, stores the artifact under a slug of `AgentResult.filename_hint` and persists results.
The screening agent computes the score, the keyword coverage and the ranking in code; the model only
classifies requirements and cites profile evidence and posting quotes.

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
  participant M as Model (Anthropic)
  B->>N: POST /api/conversations/{id}/messages (input: postings + context)
  N->>A: forward (cookie, Origin)
  A->>A: auth, CSRF Origin check, validate input, ownership
  A->>DB: TX: insert run(running) + user message, conditional wallet debit, ledger row
  alt insufficient credits / active run
    A-->>B: 402 / 409 problem+json (nothing persisted)
  end
  A->>X: start task(run_id)
  A-->>B: 200 text/event-stream (subscribe to run channel)
  X->>M: Pydantic AI run (NativeOutput, grounding validator)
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
  (`LOGFIRE_INCLUDE_CONTENT=false`); passwords, cookies and tokens are never logged.

## 7. Frontend

Next.js 16 (App Router, `output: "standalone"`), React 19, Tailwind CSS v4, shadcn/ui and the
shadcn AI Elements patterns, AI SDK 7 `useChat` with a `DefaultChatTransport` pointed at the
same-origin proxy. Selected UI pieces are adapted from
[vercel/chatbot](https://github.com/vercel/chatbot) (Apache-2.0, attribution kept in
`frontend/THIRD_PARTY_NOTICES.md`); its Auth.js, Drizzle/Neon, Blob and AI Gateway
integrations are not used.
