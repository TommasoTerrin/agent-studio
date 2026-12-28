# Tasks

Branch `feat/workout-tracker` from `main` (already created, checked out in the main folder; no separate
worktree). `feat/cv-editing` is developed separately and may merge first. Read proposal.md, design.md (decision numbers below refer to it) and the delta specs
(`workout-drafting`, `workout-plans`, `workout-tracking`, `workout-insights`, `conversations`,
`agent-catalog`, `chat-workspace`) before starting. Work from `backend/` unless a path says otherwise.
**After each task: run the check it names, tick its box, and commit locally** with a conventional
commit, e.g. `feat(workouts): plan tables (2.1)`. Never push before section 8.

Rules for every task:
- Use the `test-driven-development` skill for every task marked TDD (write the failing test first).
- Load `building-pydantic-ai-agents` before Pydantic AI code (group 3), `ai-sdk` before `useChat` code
  (group 6), `frontend-design` before UI work (groups 6–7). Never write library APIs from memory.
- Unit checks: `uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest -m "not integration"`.
- Integration checks: the test database (port 5433, `export POSTGRES_HOST=localhost POSTGRES_PORT=5433 POSTGRES_USER=agent_studio POSTGRES_PASSWORD=ci-not-a-secret POSTGRES_DB=agent_studio JWT_SECRET_KEY=ci-not-a-secret`
  in the same shell, never `.env`), then `uv run alembic upgrade head && uv run pytest -m integration`.
  The database is shared with `feat/cv-editing`: after switching branches, run `alembic upgrade head`
  for this branch and never run both branches' integration tests at the same time.
- **No real model call anywhere**: `TestModel`/`FunctionModel`, `ALLOW_MODEL_REQUESTS = False`,
  `AGENT_MODEL=test`. **Secrets**: never read, print or edit `.env`; never set OS environment variables.
- Never log the description, the draft, exercise names or logged values.
- Import boundaries (`tests/test_import_boundaries.py`): `agents/` never imports `modules/`.

## 1. Setup and chart component

- [x] 1.1 Rebuild the stack on this branch: `docker compose down`, then `docker compose up --build`
  (images and volumes are shared with `feat/cv-editing`). Verify: `docker compose ps` shows every
  service healthy and `GET /api/v1/health/ready` answers 200.
- [x] 1.2 Add the shadcn/ui Chart component and its `recharts` dependency (design decision 8) with the
  shadcn CLI from `frontend/`; map its chart colors to the project tokens (ink, deep-teal accent).
  Do not draw any chart yet. If the CLI or `recharts` refuses React 19.3 / Next 16.5 (peer-dependency
  error, build or type error), **stop and ask the owner**; do not fall back to another library or to
  hand-written SVG. Verify: `npm ci && npm run lint && npm run typecheck && npm run build` pass and
  `package.json` gains only `recharts`.

## 2. Domain tables and settings

- [x] 2.1 SQLAlchemy models for `workout_plans`, `workout_exercises`, `workout_sessions`, `workout_sets`
  (decision 3: unique `source_run_id`, unique `token`, partial unique in-progress session per plan,
  unique `(session_id, exercise_id, set_no)`, `NUMERIC(5,2)` load) and one Alembic revision. Verify:
  `uv run alembic upgrade head && uv run alembic check` report no drift; `alembic downgrade -1` and
  upgrade again succeed.
- [x] 2.2 Setting `credits_workout_draft_cost` (default 1, ≥ 1) and `CREDITS_WORKOUT_DRAFT_COST` in
  `.env.example` in the same commit. Verify: the existing settings/env-example test passes.

## 3. The `workout` agent (load `building-pydantic-ai-agents` first)

- [x] 3.1 TDD input and output models in `app/agents/workout/schemas.py`: `draft` input (description
  1–4000 chars) and `WorkoutDraft` with the limits of spec `workout-drafting` "Draft content" (all
  values nullable, `reps_max ≥ reps_min`). Verify: `tests/agents/test_workout_schemas.py` covers each
  limit and the rep-range rule.
- [x] 3.2 TDD `compute_missing` and `name_key` normalization (pure functions). Verify: tests for reps
  vs time requirements, load never missing, casefold and whitespace collapse.
- [x] 3.3 Instructions and prompt: description delimited as data, no invented values, user's own
  spelling, remarks for ignored parts, `is_workout`. Verify: a prompt test asserts the delimiters and
  that the description never appears outside them.
- [x] 3.4 TDD `WorkoutAgent` (`AgentDefinition`): id `workout`, cost from settings, no actions,
  `conversation_title` per the `conversations` delta, `execute` returning the draft and the
  `workout-draft` data part, `not_a_workout` on `is_workout = false`, `agent_output_invalid` on a draft
  outside limits. Register it in `main.py`. Verify: `FunctionModel` tests for success, gaps, not a
  workout and invalid output; `tests/integration` run test shows debit, refund on `not_a_workout`, and
  `GET /api/v1/agents` lists `workout` as in the `agent-catalog` delta.

## 4. Plans API (signed-in)

- [x] 4.1 TDD `WorkoutService.save` (decision 1): source run checks (404 foreign or unknown, 422
  `invalid_source_run`), structural match with the draft, no missing value, idempotent on
  `source_run_id`, token generation. Verify: integration tests for every scenario of the
  "Save a draft as a plan", "Source draft run checks", "Server-side validation" and "Idempotent save"
  requirements, and that the balance is unchanged.
- [x] 4.2 Routes `POST /api/v1/workouts`, `GET /api/v1/workouts` (plans plus unsaved drafts),
  `GET /api/v1/workouts?source_run_id=`, `POST /api/v1/workouts/{id}/token`. Verify: integration tests
  for owner filtering (404 for user B), regeneration (old token 404, sessions kept), 405 on PUT/PATCH,
  drafts list excludes saved drafts.

## 5. Tracker API (anonymous)

- [x] 5.1 TDD session lifecycle in the service: start or resume (concurrent starts give one session),
  finish, empty session deleted, lazy close after 24 h (inject the clock). Verify: integration tests
  per scenario of "One session in progress per plan" and "Finishing a session".
- [x] 5.2 TDD set logging: in order only, prefilled values validated against draft limits, extra sets,
  undo of the last set only. Verify: integration tests per scenario of "Logging sets in order",
  "Undo the last set" and "Extra sets".
- [x] 5.3 Routes under `/api/v1/public/workouts/{token}` with explicit response models ("last time"
  from the latest completed session). Verify: integration tests that unknown and regenerated tokens give
  identical 404 bodies, the response has no owner identity or other plan, and a POST with a foreign
  `Origin` gets 403 `csrf_failed`.

## 6. Conversations and the workout chat

- [x] 6.1 TDD `exclude_agent_id` (repeatable) on `GET /api/v1/conversations`. If `feat/cv-editing` has
  merged, rebase on `main` first and build on its `HIDDEN_AGENTS` query. Verify: integration tests for
  the three scenarios of the `conversations` delta.
- [x] 6.2 Frontend hooks (from `frontend/`): `c/layout.tsx` requests `exclude_agent_id=workout`;
  `c/[id]/page.tsx` redirects workout conversations to `/workouts/c/<id>`. No other screening file
  changes. Verify: `npm run lint && npm run typecheck` and a Playwright test for the redirect.
- [x] 6.3 `lib/workouts.ts` types and fetchers; `/workouts/new` (description textarea with counter,
  cost and balance, creates the conversation and sends the first message); `/workouts/c/[id]` with
  `WorkoutChat` (`useChat` + `DefaultChatTransport`, generic `Message` primitives, run status, failure
  and refund messages via `describeRunError`). Verify: Playwright with `AGENT_MODEL=test` starts a draft
  and sees the card.
- [x] 6.4 `WorkoutDraftCard`: missing values highlighted, remarks, editable names, notes and numbers
  only, Save disabled while anything is missing, 422 field errors shown, "Saved" state with copy link
  after reload. Verify: Playwright fills a gap, saves, reloads and sees the saved state; a test with
  `<script>` in a name shows it as text.

## 7. Tracker and insights pages

- [x] 7.1 `/w/[token]` outside the `(app)` group, mobile-first (decision 7): blocks per exercise with
  target, rest and last time, sets ticked in order, prefilled editable inputs, add set, undo, finish.
  Verify: Playwright at 360px in a context without cookies logs two sets, reloads (session resumed),
  finishes; no horizontal scroll.
- [x] 7.2 TDD insights queries and `GET /api/v1/workouts/insights` (decision 6): max load per
  `name_key` per session, records with Epley only for ≤ 12 reps, sessions per ISO week for 12 weeks with
  zero weeks, adherence per session. Verify: integration tests per scenario of `workout-insights`,
  including the two-users case.
- [x] 7.3 `/workouts` page: plans with link (copy, regenerate with confirmation), drafts, sessions with
  adherence, charts built with the shadcn Chart component (Recharts) with text alternatives, empty state. Verify: Playwright signed
  in sees plans, drafts and the empty-state note; anonymous visitor is redirected to sign in.

## 8. Docs and verification

- [x] 8.1 Docs: `docs/architecture.md` (workout agent, `modules/workouts`, anonymous tracker route and
  its threat model), README section on the workout tool. Update the CLAUDE.md product line and
  "Where things live" only after `feat/cv-editing` has merged, to avoid a conflict. Verify: links
  resolve and `git diff --stat` shows only docs.
- [x] 8.2 Merge readiness: rebase on `main`; if `alembic heads` shows two heads, add a merge revision
  and verify `alembic upgrade head && alembic check`; resolve `main.py`, `settings.py`, `.env.example`
  conflicts. Verify: `uv run alembic heads` prints one head.
- [x] 8.3 Full local CI: backend unit and integration checks, `npm ci && npm run lint && npm run
  typecheck && npm run build`, `npx playwright test` against the compose stack running this branch. Verify: all
  green, output read before ticking (`verification-before-completion`).
- [x] 8.4 Final `/code-review` of the branch and fixes. Verify: no open finding of severity important.
  Done: 4 important findings fixed (`f07a6a7`); nits left open: the tracker does not refresh after a
  failed write, stored run text is cut at 2000 characters while descriptions allow 4000, a possible
  finish/log race. E2E now runs on the `docker-compose.e2e.yml` overlay (9/9 offline).
- [ ] 8.5 Push once, open the PR with `gh pr create` (template, attribution), wait for
  `gh pr checks` green, squash-merge. Verify: PR merged, `main` CI green.

## Workflow follow-up

- Archive the change locally with `/openspec-archive-change workout-tracker` after 8.4 and before the
  push in 8.5, as `docs/development-workflow.md` prescribes.
