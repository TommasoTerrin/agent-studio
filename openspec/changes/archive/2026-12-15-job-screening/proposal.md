# Proposal: job-screening

## Why

The Prospect Generator writes one qualitative report per opportunity. What the candidate actually
needs when job hunting is to paste several postings at once and see, traceably, which ones fit best
and why. The owner also decided (ADR 0007) that the app is never deployed for real: it runs locally
with Docker, each fork brings its own model, key and profile, and the owner's public profile is the
default. Credits stay as a toy spend counter that users can top up themselves.

## What Changes

- **Job Screening agent** (`job-screening`) replaces the Prospect Generator. Input: 1 to
  `SCREENING_MAX_POSTINGS` (default 6) pasted postings plus optional free-text context. Cost:
  `CREDITS_SCREENING_GROUP_COST` (default 1) per started group of 3 postings, i.e. `ceil(n/3)`.
- Per posting, the model (one call per posting, in English whatever the posting language) extracts
  requirements, classifies them must-have / nice-to-have, judges each met / partial / missing and cites
  profile evidence ids. **Code** validates every id (invented ids are retried, then dropped and
  flagged; a met/partial judgment without valid evidence becomes missing), computes the **score**
  (must-have 3, nice-to-have 1; met 1, partial 0.5, missing 0; weighted fraction x 100) and a
  deterministic **keyword coverage**. Missing must-haves are flagged, never zero the score.
- One grounded, printable HTML **screening report** ranks the postings by score with per-posting
  requirement tables and evidence (same security rules as today's documents).
- **BREAKING, removed**: the Prospect Generator agent, its prompt, templates, CLI, offline model and
  tests, the frontend "new prospect" flow and the `prospect-generation` / `prospect-document` specs.
  No data is deleted: old prospect conversations stay readable (read-only) and their documents
  downloadable. `CREDITS_PROSPECT_RUN_COST` is replaced by `CREDITS_SCREENING_GROUP_COST`.
- The agent contract gains an input-dependent cost, a conversation title and a download filename hint,
  so `modules/` no longer reads prospect brief fields.
- **Public profile as default**: a committed public twin of the owner's profile
  (`backend/profiles/tommaso-terrin.public.yaml` + photo, phone/email/home location removed) becomes
  the `.env.example` default; schema flag `metadata.public` (validated: no phone, email or location);
  `GET /cv` serves synthetic or public profiles to every signed-in user; the image ships example and
  public profiles, never private ones.
- **Self-service top-up**: `POST /api/v1/credits/top-ups` (max `CREDITS_TOPUP_MAX` per click,
  idempotent, through `CreditService`) and a new `/account` page with balance, history and the button.
- ADR 0007 (written with this proposal); CLAUDE.md, README, architecture and the pending
  `evaluations-and-observability` change updated to the screening agent.

Out of scope: tailored summary/headline (`tailored-summary`), fetching links or company pages
(`company-context`), real-model evaluations and any real-model run in this change (the owner's key is
broken; see `evaluations-and-observability`), multi-provider support / OrcaRouter (later, with an
ADR), payments of any kind, a profile editor.

Depends on: `cv-profile-and-template`, `chat-and-artifacts`.

## Capabilities

### New Capabilities
- `job-screening`: screening request, cost, per-posting analysis, grounding, scoring, keyword
  coverage, ranking, limits and offline model.
- `screening-report`: the printable HTML report rendered from the grounded analysis.

### Modified Capabilities
- `candidate-profile`: public flag and redaction rule, committed public twin as the documented default.
- `cv-document`: public profiles visible to every signed-in user.
- `credit-ledger`: self-service top-up as a second way to increase a balance.
- `agent-catalog`, `agent-runs`, `conversations`, `artifacts`, `run-streaming`: input-dependent cost,
  agent-provided title and filename, per-posting progress.
- `chat-workspace`: screening composer, read-only retired conversations.
- `web-session`: account page with top-up.
- `prospect-generation`, `prospect-document`: all requirements removed.

## Impact

Backend: new `app/agents/screening/`, `app/agents/prospect/` deleted, `model_factory.py`,
`registry.py`, `main.py`, `modules/{runs,conversations,artifacts,credits}`, `api/v1/{agents,credits,cv}`,
`profile/schema.py`, settings (+2 new, 1 renamed variable), migration 0004 (ledger type check).
Frontend: screening composer, `/account` page, header link, read-only conversations. Profiles:
public YAML + photo committed by the owner. Docs: ADR 0007, CLAUDE.md, README, architecture.
