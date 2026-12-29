# CLAUDE.md — Agent Studio

Agent Studio is a personal job-application kit and public portfolio project (ADR 0006): the candidate is
the only user. Users sign in, spend credits (a spend cap) to run agents through a chat UI, and receive
generated documents; the candidate profile also renders as a printable two-page CV. Its agent is
**Job Screening**: it compares one or more job postings with a structured candidate profile and produces
a grounded, printable HTML report that ranks the postings by fit and flags what is missing. The
agent also tailors the CV to one screened posting: it proposes a grounded 60–90-word summary and an
approved headline (shown in the chat as a proposal card with a why table, never as a document) and
renders the two-page CV with the accepted or edited summary and headline at zero cost, without a model
call. An administrator can also edit the candidate profile itself on the CV page — by hand, or with
grounded AI rewrite proposals that cost credits — with list limits, validation, a version token and a
history folder of the files each save replaced, so edits can be reviewed and restored. It is a
candidate-side tool, not a hiring/ranking system. A second, personal tool for the same owner is the
**Workout** agent: it turns a free-text workout into a structured draft plan (proposal card, editable,
saved for free by a service endpoint, not a run), and each saved plan gets an anonymous, revocable
mobile tracker link `/w/<token>` for logging sets; `/workouts` shows plans, drafts and progress charts.
The app is never deployed for real: it runs locally
with Docker, and each fork brings its own model, key and profile, with the owner's public profile as the
default (ADR 0007).

## Where things live

| What | Where |
|---|---|
| Requirements (source of truth) | `openspec/specs/` (current) and `openspec/changes/<name>/` (in flight) |
| Why decisions were made | `docs/adr/` — read `docs/adr/README.md` and open only the ADRs relevant to the task whose status is Accepted; supersede with a new ADR |
| Architecture overview, diagrams | `docs/architecture.md` |
| Backend (FastAPI, Python 3.13, uv) | `backend/app/{core,db,models,api,modules,agents}`, tests in `backend/tests`, evals in `backend/evals` |
| Frontend (Next.js 16, React 19, AI SDK 7) | `frontend/src` |
| Candidate profile (schema v2) | `backend/profiles/example.synthetic.yaml` (committed, fictional) and the owner's public twin `backend/profiles/*.public.*` (committed, default profile); a fork's real profile and photos stay under `backend/profiles/private/` or `*.private.*` (gitignored) |
| Profile store and editing (ADR 0009) | `backend/app/profile/store.py` (one loaded profile, version token) and `backend/app/profile/editing/` (ids, merge, prepare_edit, writer, history, restore); HTTP surface in `backend/app/modules/cv_editing/` |
| Workout tool | agent `backend/app/agents/workout/`; domain (plans, sessions, sets, insights, anonymous tracker API) `backend/app/modules/workouts/`; pages `frontend/src/app/(app)/workouts/` and the anonymous tracker `frontend/src/app/w/[token]/` |

Module rules: routers in `api/` are thin; business logic and transactions live in `modules/*` services;
`agents/` contains only AI-specific code and never imports `modules/`; only `agents/model_factory.py`
knows about model providers. The frontend has no business logic: it talks to FastAPI through the
same-origin proxy `frontend/src/app/api/[...path]/route.ts`.

## Commands

```bash
# Full stack (needs a filled .env at the repo root)
docker compose up --build

# Backend (from backend/)
uv sync
uv run ruff check . && uv run ruff format --check . && uv run pyright
uv run pytest -m "not integration"          # unit tests, no DB, no network
uv run pytest -m integration                # needs PostgreSQL (docker compose up -d postgres) and POSTGRES_*/JWT_SECRET_KEY in the process environment; tests never read the root env file
uv run alembic upgrade head                 # migrations; `alembic check` detects model drift
uv run python -m app.cli create-admin --email you@example.com

# Frontend (from frontend/)
npm ci && npm run lint && npm run typecheck && npm run build
npx playwright test                         # E2E against the compose stack started with the E2E overlay:
# docker compose -f docker-compose.yml -f docker-compose.override.yml -f docker-compose.e2e.yml up -d --build --wait
# (forces AGENT_MODEL=test whatever .env says; never run Playwright against the plain stack, it may use a real model)

# Evaluations (manual, real model, costs money) — from backend/
uv run python -m evals.screening.run         # planned in evaluations-and-observability
```

## Configuration and secrets

- All configuration comes from the root `.env` (gitignored) via pydantic-settings `Settings`
  (`backend/app/core/settings.py`). `.env.example` documents every variable; when adding or renaming a
  variable, update `.env.example` in the same commit (a test enforces this).
- **Never read, print, edit or copy `.env`.** Claude Code is denied access to it (shell deny rules
  match any path containing `.env`, so read `.env.example` with the Read tool, not the shell).
  Tests must not load `.env`: use `Settings(_env_file=None, ...)` or the settings override fixture. If a secret is needed
  (e.g. `OPENAI_COMPATIBLE_API_KEY`), ask the user to set it. Do not set OS environment variables.
- Never commit secrets, private profiles, or personal data. Never log passwords, tokens, cookies, API
  keys, profile text, briefs or model outputs (Logfire content capture is off by default).

## Workflow

**Follow [`docs/development-workflow.md`](docs/development-workflow.md)** for the per-change loop
(fresh session, local commits, final `/code-review`, archive locally, push once, single CI run, squash-merge,
resuming, PR template, model escalation after two failed attempts).

**OpenSpec** owns requirements and tasks. Before implementing, read the change's `proposal.md`,
`specs/`, `design.md` and `tasks.md`. Use `/openspec-apply-change <name>` to implement (tick each
task and commit as you go, so another session can resume), `/openspec-update-change` to revise a plan,
`/openspec-archive-change <name>` locally on the feature branch after the final verification, before the push.
Do not create a competing planning system (no ad-hoc plan files).

Change order: `foundation` → `identity-and-credits` → `prospect-agent` → `chat-and-artifacts` →
`cv-profile-and-template` → `job-screening` → `tailored-summary` → `model-providers` → `workout-tracker` →
`cv-editing` → `company-context` → `evaluations-and-observability` → `production-hardening`.

**Superpowers skills** (vendored in `.claude/skills/`, only these three):
- `test-driven-development` — for business logic and behavior (red → green → refactor). Not for trivial
  config or docs.
- `verification-before-completion` — before ticking a task, claiming tests/CI pass or opening a PR:
  run the command and read its output.
- `systematic-debugging` — for any unexpected failure; find the root cause, no speculative patches.

**Library skills** (official, vendored in `.claude/skills/`, see `LIBRARY_SKILLS_VENDORED.md`):
`building-pydantic-ai-agents` (Pydantic AI v2), `logfire-evals` (Pydantic Evals), `logfire-instrumentation`,
`pydantic-ai-harness` (reference only, runtime excluded), `ai-sdk` (AI SDK 7; reads `node_modules/ai/docs`).
Load the relevant one before writing code against these libraries — never write their APIs from memory.
Project rules override them: no `logfire auth`/project creation/MCP setup, no AI Gateway, no Harness runtime.

**frontend-design** plugin (project scope) — use for UI and document styling. Visual identity: warm
paper background, ink text, one deep-teal accent, serif display + clean sans; no purple gradients,
robot imagery or decorative AI effects.

## Testing rules

- Unit/integration tests and CI never call a real LLM: use `TestModel`/`FunctionModel`, set
  `pydantic_ai.models.ALLOW_MODEL_REQUESTS = False` in test setup.
- Integration tests use real PostgreSQL (credit concurrency, partial indexes, JSONB). No SQLite.
- Real-model runs (CLI, evals) only when explicitly needed; report actual results only.

## Security requirements

Argon2id passwords; JWT only in `HttpOnly; SameSite=Lax` cookie; CSRF `Origin` check on unsafe methods;
every user-owned query filters by owner and returns 404 for foreign resources; posting text is untrusted
data for the model; model output is never rendered as raw HTML (Jinja2 autoescape, artifact CSP, sandboxed
iframe); credit movements only through `CreditService` in a DB transaction with idempotency keys.

## Git and PRs

Trunk-based: `main` is always releasable and protected. One short-lived branch and one PR per OpenSpec
change (`feat/foundation`, `feat/auth-credits`, `feat/prospect-agent`, `feat/chat-artifacts`,
`feat/cv-profile-template`, `feat/job-screening`, `feat/tailored-summary`, `feat/model-providers`, `feat/workout-tracker`,
`feat/cv-editing`,
`feat/company-context`, `feat/evals-observability`, `chore/production-hardening`). Conventional commits. Commit locally during the
change and push once at the end after running all CI checks locally; open PRs with `gh pr create`; merge
with squash only after `gh pr checks` is green.
Never force-push, rewrite history, bypass checks or skip hooks.

## Explicitly excluded

Redis, Celery/queues, vector DBs/RAG, MinIO/S3, Kubernetes, microservices, OAuth/social login, Stripe or
any payment, LiteLLM proxy container, server-side PDF (Playwright/Chromium), multi-agent orchestration,
Auth.js/Neon/Vercel Blob/AI Gateway from the chatbot template, extra state-management libraries.
Adding any of these requires a real requirement and a new ADR.
