# Proposal: tailored-summary

## Why

The screening report tells the candidate which postings fit and why, but the CV that goes out is
still the generic one. For the postings worth applying to, the candidate needs a CV whose summary and
headline speak to that posting, without the model inventing anything: every sentence must trace back
to the profile and to the posting requirements found by the screening.

## What Changes

- After a successful screening, each posting gets a **"Tailor CV"** action in the chat. The user picks
  the postings (never automatic). Tailoring is a separate run in the same conversation, one posting
  per run, costing `CREDITS_TAILOR_COST` (default 1) credit, refunded on failure.
- The tailoring run reuses that posting's grounded requirements and evidence from the stored
  screening result and proposes **in the chat**: an English summary of 60-90 words, a headline chosen
  only from the profile's `headline_options`, and a "why" table (visible only to the user) mapping
  each summary sentence to the posting requirements it addresses and the profile evidence ids.
- **Grounding computed in code**: every sentence cites profile ids (details included); invented ids
  are dropped; a sentence with no valid evidence, a summary outside 60-90 words / 650 characters or a
  headline outside the approved list is sent back to the model (at most 2 retries); if it still
  fails, the run fails and is refunded. There is no keyword filter: the model may relate the profile
  to adjacent skills the posting asks for (phrased honestly), because the user reviews every proposal
  and its cited evidence before creating the CV.
- The user **accepts** the proposal or **edits** it (summary text; headline only from the approved
  list), then **"Create CV"** renders the existing two-page CV with those overrides as a printable
  artifact. Accept, edit and Create CV make no model call and cost nothing (zero-cost runs write no
  ledger entry). A hand-edited summary is checked only against the CV limits (no 60-word minimum);
  accepted and edited summaries produce the same kind of CV, with no edit marker.
- The single Job Screening agent gains a discriminated input (`screen` | `tailor` | `render_cv`);
  stored screening inputs without a kind keep validating. The agent contract gains optional
  artifacts, extra message data parts, a source run and per-action costs, so `agents/` still never
  imports `modules/`.
- Screening runs now also store and stream a `data-screening` part (run id, postings with index,
  name, score) that the Tailor actions use. Screenings created before this change get no Tailor action.
- The offline test model (`AGENT_MODEL=test`) produces a deterministic grounded proposal, so the
  whole flow runs in Docker without a key.
- README gains a "Use your own CV" section: a ready-to-copy prompt that turns an existing CV into the
  profile YAML following `backend/profiles/TEMPLATE.yaml`, then the `validate-profile` CLI check. No
  converter agent; the profile structure is unchanged (hidden `details` stay optional).

Out of scope: reordering or filtering skills/experience, cover letters, fetching links
(`company-context`), real-model runs and evaluations (`evaluations-and-observability`; the key is
broken), provider changes, payments, server-side PDF.

Depends on: `job-screening`, `cv-profile-and-template`, `chat-and-artifacts`.

## Capabilities

### New Capabilities
- `cv-tailoring`: tailor request and cost, source run rules, summary proposal, grounding and retry
  rules, adjacent skills under user review, review/edit, Create CV, offline model.

### Modified Capabilities
- `job-screening`: screening results expose their postings for tailoring (`data-screening` part).
- `agent-catalog`: listing exposes per-action costs and the discriminated input schema.
- `agent-runs`: runs may reference a source run of the same conversation; runs may succeed without an
  artifact; zero-cost runs.
- `credit-ledger`: a zero-cost run writes no debit or refund entry.
- `run-streaming`: extra data parts in stream and history; artifact only when a document exists;
  error text for runs that charged nothing.
- `chat-workspace`: Tailor CV actions, proposal card with accept/edit/Create CV, run phases per action.

## Impact

Backend: `app/agents/registry.py` (contract), `app/agents/screening/` (input union, new `tailor/`
code: schemas, grounding, prompt, instructions, agent, offline, definition branches),
`modules/runs/{service,executor,stream,texts}.py`, `modules/credits/service.py`, `api/v1/agents.py`,
`main.py` (CV assets to the agent), settings + `.env.example` (`CREDITS_TAILOR_COST`). No migration.
Frontend: `lib/studio.ts`, `message-parts.tsx`, `chat-view.tsx`, new tailor card component. Docs:
README, CLAUDE.md, `docs/architecture.md`.
