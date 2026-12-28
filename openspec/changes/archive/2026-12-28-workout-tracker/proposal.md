# Proposal: workout-tracker

## Why

Agent Studio has one agent family (screening, tailoring, CV editing). A second, unrelated agent shows
that the platform (auth, credits, conversations, runs) really is agent-agnostic, and it gives the owner a
tool they use every week: turning a free-text gym routine into a structured plan, logging what was
actually lifted from a phone, and seeing progress over time. The v1 is deliberately small, single-shot
and independent of the future `agent-hub` change.

## What Changes

- **New agent `workout`** (one action, `draft`): the user describes a workout in one message; the model
  returns a structured draft (title; exercises with name, notes, kind `reps` or `time`, sets, reps
  min/max or seconds, planned added load, rest). Values the model could not read stay empty and are
  never invented; code, not the model, lists what is missing. Fixed cost `CREDITS_WORKOUT_DRAFT_COST`,
  refunded on failure; a text that is not a workout fails with `not_a_workout`.
- **Proposal card → Save**: the draft is shown as an editable card (exercise names, numbers and notes
  only; no adding, removing or reordering). **Save** calls a service endpoint, not a run: free,
  idempotent per draft run, revalidated server-side, and returns the plan's tracker link.
- **Plans and sessions** (`modules/workouts`, own tables in the same PostgreSQL): a saved plan is
  immutable and repeatable; each use is a session; each logged set records reps or seconds and the
  optional added load. One link per plan, regenerated to revoke.
- **Anonymous tracker `/w/<token>`** (mobile-first, no login): shows only that plan; start or resume
  the one session in progress, tick sets in order (prefilled, editable), add a set, finish. Stale
  sessions close after 24 h; empty sessions are discarded.
- **Signed-in `/workouts`**: plans with their link, sessions, reopenable unsaved drafts, and four
  insights: max load per exercise over time, personal records, sessions per week, planned-vs-done
  adherence per session, drawn with the shadcn/ui Chart component (Recharts).
- **Entry without the hub**: `/workouts/new` and `/workouts/c/<id>` with a workout-specific chat view
  that reuses only generic chat primitives; screening components stay untouched apart from two small
  hooks. Workout conversations leave the screening sidebar through an additive `exclude_agent_id`
  filter on the conversation list, and `/c/<id>` redirects a workout conversation to its own page.
  Both are interim: `agent-hub` will replace them with its per-agent workspaces.

## Capabilities

### New Capabilities
- `workout-drafting`: the `workout` agent, its draft input and output, missing-value detection, cost
  and failure codes, and the draft proposal card.
- `workout-plans`: saving a draft as an immutable plan, the owner's plan and draft lists, the tracker
  link and its regeneration.
- `workout-tracking`: the anonymous tracker page and API: sessions, logged sets, their lifecycle.
- `workout-insights`: the owner's progress views computed from plans and logged sets.

### Modified Capabilities
- `conversations`: the list accepts an optional `exclude_agent_id` filter; workout conversation titles.
- `agent-catalog`: the listing includes the `workout` agent and its draft cost.
- `chat-workspace`: the sidebar leaves out workout conversations; `/c/<id>` redirects them.

## Impact

- Backend: new `app/agents/workout/`, new `app/modules/workouts/` with routers under `/api/v1/workouts`
  and `/api/v1/public/workouts/{token}`, one Alembic migration, one new setting (plus `.env.example`),
  registration in `main.py`, an additive filter in the conversation list.
- Frontend: new routes `/workouts`, `/workouts/new`, `/workouts/c/[id]`, `/w/[token]`; one new
  dependency, `recharts`, through the shadcn/ui Chart component.
- Runs in parallel with `cv-editing`: expected merge conflicts in `main.py`, `settings.py`,
  `.env.example`, the conversation list, Alembic heads and docs (see design).
- Scope stays within ADR 0006 (a personal tool for the owner); no new ADR in this change.

Out of scope: multi-turn clarification (needs the hub's history); editing a plan after saving;
duplicating plans; offline/PWA; rate limiting of the anonymous API (`production-hardening`); sharing
with people without an account or real multi-user use (would need a new ADR); RPE, distance and pace,
muscle groups, exercise catalogue, weekly volume; reminders and calendar; the hub integration.
