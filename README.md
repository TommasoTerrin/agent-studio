# Agent Studio

> A personal job-application kit (the candidate is the only user, see ADR 0006): it renders a
> structured candidate profile as a two-page CV, and its agent, **Job Screening**, ranks the job
> postings you paste against that profile and writes a grounded, printable report explaining where
> the fit is and what is missing. A second personal tool, the **Workout** agent, drafts workout
> plans, gives each saved plan a private tracker link for the phone, and charts the training.

**Status: design complete, implementation in progress.** The architecture, ADRs and OpenSpec changes
are in place; features land as one pull request per change (see [Roadmap](#roadmap)). This README is
updated as each slice is merged — nothing below claims to work before it does.

Agent Studio is never deployed for real: it is a local portfolio piece that runs with Docker, and
each fork brings its own model, key and candidate profile (ADR 0007).

## What it does

1. A user signs up and receives 10 credits.
2. They open a screening conversation and paste up to six job postings (with optional context).
3. FastAPI checks and debits the run's cost, then analyses the postings with a Pydantic AI agent
   against a structured candidate profile, one model call per posting. Progress streams live into the
   chat.
4. Each analysis must cite evidence ids that exist in the profile and must quote the posting; the
   model is asked to correct itself otherwise. The score, the keyword coverage and the ranking are
   computed in code, never by the model.
5. The report is rendered deterministically to HTML (Jinja2), stored, previewed inline, downloadable,
   and printable to PDF from the browser, one posting per page.
6. Failed runs are refunded exactly once.
7. From a screening, **Tailor CV** proposes a grounded summary (60–90 words) and an approved headline
   for one posting, shown as a card in the chat with a why table of requirements and cited evidence —
   no document. Review or edit it locally, then **Create CV** renders the two-page CV with the chosen
   summary and headline as a printable HTML artifact (zero cost, no model call).
8. A second tool drafts workout plans: describe a workout, edit the draft card, save it as an
   immutable plan with its own tracker link (`/w/<token>`, no account needed), log sets from the
   phone, and read the load progression, records, weekly frequency and adherence on `/workouts`.

The candidate profile is deployment configuration. This repository ships the owner's **public**
profile by default; see [Use your own profile](#use-your-own-profile).

## Architecture

```mermaid
flowchart LR
  B[Browser] -- HTTPS, cookies, SSE --> F[Next.js frontend<br/>UI + /api proxy]
  F -- /api/v1 --> A[FastAPI backend<br/>auth · credits · runs · artifacts]
  A --> P[(PostgreSQL)]
  A --> V[[Artifact volume]]
  A -- Pydantic AI --> M[OpenAI-compatible endpoint<br/>router or local server]
  A -. OTel .-> L[Logfire]
```

- Modular monolith: thin routers, business services, isolated `agents/` package ([ADR 0001](docs/adr/0001-modular-monolith.md)).
- Pydantic AI with one pluggable OpenAI-compatible provider, chosen from configuration ([ADR 0008](docs/adr/0008-model-providers.md), superseding ADR 0002).
- PostgreSQL only; HTML artifacts on a volume behind a storage interface ([ADR 0003](docs/adr/0003-postgres-and-local-artifact-storage.md)).
- Transactional credit wallet + immutable ledger, race-free debits, idempotent refunds ([ADR 0004](docs/adr/0004-transactional-credit-ledger.md)).
- Same-origin topology, HttpOnly cookie auth, runs decoupled from the SSE stream ([ADR 0005](docs/adr/0005-same-origin-topology-and-run-streaming.md)).

Details and diagrams: [docs/architecture.md](docs/architecture.md).

## Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.13, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2 (async), Alembic, Jinja2 |
| Agents | Pydantic AI, Pydantic Evals, any OpenAI-compatible endpoint (router or local server; `test` offline model for demos) |
| Data | PostgreSQL 17, local Docker volume for artifacts |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS v4, shadcn/ui, Vercel AI SDK 7 |
| Observability | Pydantic Logfire (optional) |
| Quality | Pytest, Ruff, Pyright, ESLint, Playwright, GitHub Actions |
| Dev workflow | OpenSpec (specs/changes), Claude Code with selected Superpowers skills |

## Repository layout

```
backend/          FastAPI app, agents, migrations, tests, evals
frontend/         Next.js app
docs/             architecture, ADRs, evaluation and observability notes
openspec/         specifications and change proposals (source of truth for requirements)
.claude/          project-scoped Claude Code skills and settings
```

## Getting started

```bash
cp .env.example .env     # then fill POSTGRES_PASSWORD and JWT_SECRET_KEY (and your model endpoint for real runs)
docker compose up --build
# open http://localhost:3000
```

`docker compose up` starts PostgreSQL, the backend (migrations run on start) and the frontend, and
waits for each health check. Generate a JWT secret with
`python -c "import secrets; print(secrets.token_urlsafe(64))"`.

Locally, Compose also publishes PostgreSQL on `127.0.0.1:5432` and the backend on `127.0.0.1:8000`
(`docker-compose.override.yml`). In production run `docker compose -f docker-compose.yml up -d`, which
publishes only the frontend.

Development checks (see [CLAUDE.md](CLAUDE.md) for the full list):

```bash
cd backend && uv sync && uv run pytest -m "not integration"
cd frontend && npm ci && npm run lint && npm run typecheck && npm run build
```

All configuration variables are documented in [`.env.example`](.env.example).

## Choose your model

Agent Studio speaks one provider: an **OpenAI-compatible endpoint** you choose and pay for. With
the defaults it runs the offline `test` model; for real analyses set three values in `.env`.

The reference setup is [OrcaRouter](https://docs.orcarouter.ai), a router that serves every model
family behind one OpenAI-compatible API. Create a key in the OrcaRouter dashboard, list the model
ids with `curl -H "Authorization: Bearer $OPENAI_COMPATIBLE_API_KEY" https://api.orcarouter.ai/v1/models`
(`GET /v1/models`), and put them in `.env`:

```dotenv
AGENT_MODEL=openai-compatible:<vendor/model>
OPENAI_COMPATIBLE_BASE_URL=https://api.orcarouter.ai/v1
OPENAI_COMPATIBLE_API_KEY=
```

`OPENAI_COMPATIBLE_API_KEY` is left blank in the example: paste your own key there. The model id
is whatever the endpoint calls the model — `openai/gpt-4o-mini`, `anthropic/claude-sonnet-4.6`,
`deepseek/deepseek-chat` — and slashes and colons are passed through untouched.

A local model works the same way with no key. With [Ollama](https://ollama.com) running on the
host, inside Compose the host is `host.docker.internal`:

```dotenv
AGENT_MODEL=openai-compatible:llama3.3:70b
OPENAI_COMPATIBLE_BASE_URL=http://host.docker.internal:11434/v1
OPENAI_COMPATIBLE_API_KEY=
```

Two details worth knowing:

- **Effort.** `AGENT_EFFORT` (`low` … `max`, default `high`) is sent as the model's reasoning effort.
  Some endpoints reject the parameter or a level; the run fails, is refunded, and you lower
  `AGENT_EFFORT` (e.g. `medium`).
- **Output mode is automatic.** The factory reads the model's profile and uses native JSON-schema
  output when the model supports it, prompted JSON otherwise — instructions, validation and retries
  are the same either way. Nothing to configure.

Any other `AGENT_MODEL` prefix (or a missing base URL) fails the run with a clear message naming the
missing variable and refunds the credit. Keys are read from `Settings` only, never from the process
environment.

## Accounts, credits and admin

- **Sign up / sign in** at `/sign-up` and `/sign-in`. The session is an `HttpOnly; SameSite=Lax` cookie set
  by FastAPI; unsafe requests must come from `APP_BASE_URL` (CSRF origin check). A new account gets
  `CREDITS_INITIAL_GRANT` credits (default 10), visible in the header.
- **Credits** are a wallet plus an immutable ledger. `GET /api/v1/credits` returns the signed-in user's
  balance, the self-service top-up limit (`topup_max`) and ledger entries (newest first,
  `?page=1&page_size=20`, max 100). Only `CreditService` moves credits: debits are race-free, refunds,
  grants and top-ups are idempotent.
- **Top up** your own balance at `/account`: one click adds `CREDITS_TOPUP_MAX` credits (default 10),
  recorded as a `self_topup` entry. No payment is involved — it is a local spend counter. The button
  reuses one idempotency key until it succeeds, so a double click cannot credit twice. `POST
  /api/v1/credits/top-ups` takes `{"amount": 1..topup_max, "idempotency_key": "..."}` and returns 201
  the first time and 200 with the original entry on a replay.

  ![Account page with balance, top-up button and credit history](docs/images/account.png)

- **Admin CLI** (from the repository root; it prompts for the password, never take it as an argument):

  ```bash
  uv --directory backend run python -m app.cli create-admin --email you@example.com
  uv --directory backend run python -m app.cli promote --email someone@example.com
  ```

  Inside the Compose stack: `docker compose exec backend python -m app.cli promote --email someone@example.com`.
- **Grant credits** (admin only) with `POST /api/v1/admin/credit-grants`. Reusing the same
  `idempotency_key` returns the original grant (HTTP 200) instead of crediting again; an unknown email is a 404.
  Signed in as an admin (cookie jar `jar`):

  ```bash
  curl -b jar -H 'Origin: http://localhost:3000' -H 'content-type: application/json'     -d '{"email":"user@example.com","amount":5,"reason":"Welcome","idempotency_key":"welcome-1"}'     http://localhost:3000/api/v1/admin/credit-grants
  ```

## Using the chat workspace

After signing in you land on **New screening** (`/c/new`):

1. Paste one or more job postings (up to `SCREENING_MAX_POSTINGS`, default 6). Each posting takes an
   optional label and the posting text; the limits are enforced in the form and come from the agent's
   input schema. An optional *Context* field carries anything the postings leave implicit.
2. The composer shows the cost of the current input (`ceil(postings / 3) ×
   CREDITS_SCREENING_GROUP_COST` credits) and your balance, and updates as postings are added or
   removed.
3. **Screen postings** creates a conversation, charges the run and streams it: a status line (reading
   the postings, writing the report), one line per posting as it is analysed, then an artifact card.
4. Select the card to open the preview next to the chat. **Download** saves the HTML file and **Print**
   opens the browser's print dialog for the report only, so you can save a PDF (A4, one posting per
   page). The preview is a sandboxed frame without scripts.
5. **Edit postings and run again** reopens the composer prefilled with the previous input. The sidebar
   lists your screenings (on a phone it sits behind the *Screenings* button); reloading or revisiting a
   conversation shows the persisted result.

The report ranks the postings by score, shows the must-have and nice-to-have requirements with the
profile evidence that meets them, and flags what the profile does not cover — a missing must-have is
reported, never hidden.

![A screening of four postings with the report open in the preview](docs/images/screening-report.png)

*Captured with `AGENT_MODEL=test`: the offline model's scores are placeholders, not a real assessment.*

With too few credits, or while another run is active, submitting shows a clear message and nothing is
charged. A failed run is refunded and the chat says so. Conversations created with an agent that has
since been removed still open: their documents stay readable and printable, without a composer.

To try the whole flow without an API key, set `AGENT_MODEL=test` in `.env` (a deterministic offline
model that builds analyses from the configured profile; it is refused when `ENVIRONMENT=production`),
or keep `.env` as it is and start the stack with the overlay `docker-compose.e2e.yml`, which forces it
(this is how the Playwright E2E suite runs).

### Tailor CV and create the CV

1. Below a finished screening the chat lists its postings in rank order, each with **Tailor CV** and its
   cost. Choosing it starts a tailor run for that posting only, with the user message
   `Tailor CV for <posting label>`.
2. The tailor run reuses the requirements and evidence the screening stored for that posting (the
   posting is not analysed twice) and costs `CREDITS_TAILOR_COST` (default 1 credit; refunded if the
   run fails). It produces no document: the answer is a **proposal card** with an English summary of
   60–90 words, a headline chosen from the profile's `headline_options`, and a **why table** that pairs
   every summary sentence with the posting requirements it addresses and the profile evidence it cites
   (id and label).
3. **Accept** keeps the proposal as is; **Edit** opens a summary box with live word and character
   counts (at most 90 words and 650 characters, shorter is fine) and a headline picker limited to the
   approved options. Editing happens in the browser: no request, no model call, no credit is spent.
4. **Create CV** — enabled while the summary is non-blank and within the limits — starts a zero-cost
   run (no model call, no ledger entry) that renders the profile's two-page CV with the accepted or
   edited summary and headline. The result is a document card titled `CV · <posting label>` that opens
   in the preview panel; **Download** saves `cv-<posting label>-<date>.html` and **Print** opens the
   browser's print dialog for the CV. Accepted and edited summaries produce the same title, card and
   document: no edit marker is stored.
5. Reloading the conversation shows the persisted proposal card again (local edits are discarded) and
   any CV already created.

![A tailor proposal card with the why table and the Accept, Edit and Create CV actions](docs/images/tailored-cv.png)

*Captured with `AGENT_MODEL=test`: the offline proposal stitches profile sentences together and its
requirement matches are placeholders; a real model writes the summary and matches adjacent skills.*

Run costs with the defaults: a screening costs `CREDITS_SCREENING_GROUP_COST` (1) per started group of 3
postings, a tailor run costs `CREDITS_TAILOR_COST` (1) per posting, and Create CV is free — a zero-cost
run writes no ledger entry. With a configured profile that is neither synthetic nor public (a private
copy), only administrators can create the CV; other users get a 404.

## Workout plans and tracker

The studio's second personal tool drafts workout plans and follows them from a phone.

1. From `/workouts` choose **New plan** (`/workouts/new`) and describe the workout in words (for
   example `Push day: bench press 4x8 at 60 kg, rest 2 minutes, plank 3x45s`). The run is an ordinary
   conversation of the `workout` agent, charged `CREDITS_WORKOUT_DRAFT_COST` (default 1 credit,
   refunded if it fails) and kept out of the screening sidebar.
2. The draft arrives as a card: one editable row per exercise (name, sets, reps or seconds, load,
   rest, notes). Values the description left out are flagged `Missing:` and **Save plan** stays
   disabled until they are filled in and within the limits; hints from the agent sit above the
   buttons. Editing happens in the browser and every value is re-validated by the backend on save.
3. **Save plan** is free, calls no model and creates no run: it stores an immutable plan
   (`POST /api/v1/workouts`, idempotent per draft run) and returns its tracker link `/w/<token>`.
   A saved plan cannot be edited: changing it means drafting and saving a new one.
4. Open the link on any device — no account or cookie is needed. The tracker shows each exercise
   with its target, rest and the last time you did it; start a session, log sets in order with the
   previous set (or the target) prefilled, undo the last set, finish. Reloading resumes the session
   in progress; a session left open for 24 hours is closed when next read.
5. `/workouts` lists your plans with their link (**Copy link**, or **Replace link** after a
   confirmation: the old link then answers 404 and past sessions are kept), your unsaved drafts
   (each opens its conversation, ready to save) and insights computed from your completed sessions
   only: max load per session per exercise (one series per exercise, grouped by normalized name),
   records (heaviest load; estimated one-rep max with Epley's formula for sets of at most 12 reps;
   longest time), completed sessions per ISO week for the last 12 weeks including zero weeks, and
   planned versus done for each session. Every chart has a text alternative, and insights are
   visible only to the signed-in owner.

The tracker link is the only credential on `/w/<token>`: a random token of at least 256 bits, chosen
so a phone without a session can use it. Anyone holding a link can read the plan and log sets for
it, so treat it like a password; **Replace link** revokes it at once. The public responses carry the
plan title, exercises and the session state only — never the owner, the plan id or any other plan —
and every write checks the `Origin` header. Rate limiting on the public route is deferred to
`production-hardening`.

## Use your own profile

This repository commits the owner's **public** profile, `backend/profiles/tommaso-terrin.public.yaml`
plus its `.public.*` images, and `.env.example` points `CANDIDATE_PROFILE_PATH` at it: a fresh clone
runs with the owner's approved, non-personal profile. That twin must stay free of phone numbers, email
addresses, home location, client names and internal numbers — a test fails if it is not.

To screen against your own profile instead:

1. Copy `backend/profiles/TEMPLATE.yaml` to `backend/profiles/private/<your-name>.private.yaml` and put
   your photo (and education badges) next to it in `backend/profiles/private/`. Both
   `profiles/private/` and `*.private.*` are gitignored and excluded from the Docker image.
2. Fill in every section (the template explains each field); give each experience, project and skill
   group a stable id, and each hidden detail an id like `exp-1.d1`.
3. Set `CANDIDATE_PROFILE_PATH=profiles/private/<your-name>.private.yaml` in `.env` and restart. The
   default `AGENT_MODEL=test` needs no key; a real run needs `OPENAI_COMPATIBLE_BASE_URL` and
   `OPENAI_COMPATIBLE_API_KEY` and a real model id (see [Choose your model](#choose-your-model)).
4. Check it without starting the stack:
   `uv run python -m app.cli validate-profile profiles/private/<your-name>.private.yaml` (from `backend/`).

The backend validates the profile at startup and refuses to start on errors (missing file, invalid YAML,
duplicate ids, a detail id without its parent prefix, a headline that is not an approved option, an
image path outside the profile directory).

## Use your own CV

You do not have to write the profile by hand: give the prompt below together with your CV and the
contents of `backend/profiles/TEMPLATE.yaml` to any chat assistant, and save what it returns as your
profile (steps below the prompt). The read-only message shown when a profile cannot be edited from the
page links here.

```text
Fill in this candidate profile YAML file (schema version 2) from my CV.
Keep every key and its nesting; do not add new keys or sections.

Here is the template:

<paste the contents of backend/profiles/TEMPLATE.yaml here>

Here is my CV:

<paste your CV text here>

Rules:
- Output only the completed YAML, in the template's shape, with `metadata.version: 2`,
  `metadata.synthetic: false` and `metadata.public: false`.
- Never invent facts, numbers, tools, dates, degrees or languages: use only what my CV says.
  If my CV does not say something, use `null` where the template allows it or omit the item.
- Give each experience, skill group and project a stable id (lowercase letters, digits and single
  hyphens, e.g. `exp-1`, `proj-2`, `skill-backend`), unique across the whole file. Hidden details
  get ids of their parent plus `.d1`, `.d2`, ... (e.g. `exp-1.d1`).
- List experience newest first; dates are `YYYY-MM`; use `end: null` for the current role.
- `headline_options` holds 1 to 10 short headlines; `identity.headline` must be one of them.
- Write a `summary` of two or three sentences (at most 90 words and 650 characters).
- Put concrete responsibilities and results in the optional hidden `details` of experience,
  skill groups and projects: they are never printed on the CV and are the evidence the screening
  cites.
- Keep phone, email and location in `identity.contacts` only if this file stays a private copy
  (never in a public profile).
```

1. Save the answer as `backend/profiles/private/<your-name>.private.yaml` (gitignored, never baked
   into the Docker image; put your photo and education badges next to it if it references them).
2. Check it: `uv run python -m app.cli validate-profile profiles/private/<your-name>.private.yaml`
   (run from `backend/`). Fix any error it reports before starting the stack.
3. Set `CANDIDATE_PROFILE_PATH=profiles/private/<your-name>.private.yaml` in `.env` and restart.

To change it later without editing the YAML by hand, promote your account to admin and open `/cv`:
the editor on that page edits and versions a profile under `profiles/private/` (see
[Edit your CV](#edit-your-cv)).

## Edit your CV

When the configured profile is one you may edit, the CV page (`/cv`) shows an editor next to the
preview instead of the read-only notice; otherwise the notice links to
[Use your own CV](#use-your-own-cv).

- **Who can edit, and where.** Editing is for **administrators** (`role=admin`, see
  [Accounts, credits and admin](#accounts-credits-and-admin)) and only for a profile that lives under
  `backend/profiles/private/` (gitignored). The committed `TEMPLATE.yaml`, `example.synthetic.yaml`
  and `*.public.*` profiles stay read-only, so point `CANDIDATE_PROFILE_PATH` at a private copy (see
  [Use your own profile](#use-your-own-profile)) and promote yourself:
  `uv --directory backend run python -m app.cli promote --email you@example.com`. Everybody else
  sees the read-only CV. In Docker the `profiles/` tree is mounted read-only with one exception,
  `profiles/private/`, which is mounted read-write; the container runs as uid 10001, so on Linux
  hosts run `chmod -R a+rwX backend/profiles/private` once.
- **Manual editing.** Every section of the profile (identity and headline, summary, experience,
  projects, skills, education, languages and practices) can be edited, with add, remove and
  reorder and live counters against the schema limits (word and character counts for the summary).
  Existing ids never change; items created without an id receive one on save and the preview shows
  the ids it would assign.
- **AI proposals.** Next to the summary and each saved experience or project, **Rewrite with AI**
  asks the hidden `cv-editor` agent for a rewrite of that target only, optionally following an
  instruction of at most 300 characters. A proposal costs `CREDITS_CV_EDIT_COST` (default 1 credit,
  refunded if the run fails) and appears as a card with a word diff, the proposed text and a why
  table citing the evidence ids it used. Numbers not present in the source are rejected and
  evidence ids of other items are dropped. **Accept** or **Edit then accept** copies the text into
  the draft only; **Reject** discards it. Nothing is written until you save.
- **Preview, then Save.** The preview panel shows the saved CV and the draft with its changes and
  new ids. Save stays disabled until the draft has been previewed as it is now; a preview writes
  nothing and costs no credits. A draft that breaks the schema comes back as field problems next to
  the fields. If the file changed on disk since the editor loaded it, Save is refused with a
  conflict and the editor offers to reload instead of overwriting the other change.
- **History and restore.** Every save first copies the file it replaces into a history folder next
  to the profile (`history/<profile name>/<UTC timestamp>-<version>.yaml`), keeping the newest
  `PROFILE_HISTORY_KEEP` snapshots (default 30, minimum 5). **History** in the editor lists the
  snapshots newest first, shows what restoring one would change against the current profile, and
  restores it after a confirmation, as a new version. A restore that only changes text can be undone
  the same way; one that removes items added later retires their ids, so the state before it can no
  longer be restored from the editor (copy it back by hand from the history folder). A snapshot that
  no longer validates under the current schema is refused with its problems.
- **Two-page warning.** Both the read-only preview and the editor measure the rendered sheets and
  warn when the CV would print on more than two pages ("The CV is longer than two pages (page 2
  overflows)"); the warning never blocks Save. The version appears in the CV document title, so a
  CV printed to PDF keeps it in the file name (`<Name> – CV · <version>.pdf`).

## Next: observability and evaluation

Planned in `evaluations-and-observability` (not built yet):

- Logfire tracing of every request and agent run (model, latency, tokens, retries), with prompt and
  profile content excluded by default.
- A Pydantic Evals dataset that measures agent quality with real models: grounding, gap detection,
  adjacent-skill matching, forbidden claims, summary word range and grounding retries, mostly with
  deterministic evaluators plus one LLM judge. Real-model evals run manually, never in CI.

## Roadmap

| # | OpenSpec change | Delivers |
|---|---|---|
| 1 | `foundation` | Backend/frontend skeleton, Docker Compose, migrations, CI |
| 2 | `identity-and-credits` | Auth (cookie JWT, CSRF), credit wallet + ledger, sign-in UI |
| 3 | `prospect-agent` | Candidate profile, agent registry, Prospect Generator, HTML document |
| 4 | `chat-and-artifacts` | Conversations, run lifecycle + refunds, SSE streaming, chat UI, preview/download/print |
| 5 | `cv-profile-and-template` | Candidate profile v2, printable two-page CV |
| 6 | `job-screening` | Job Screening agent replacing the prospect report; multi-posting ranking, self-service credit top-up, account page |
| 7 | `tailored-summary` | Tailor CV per posting: grounded summary proposal with why table, approved headline, editable in the card; Create CV with the chosen summary at zero cost |
| 8 | `model-providers` | One OpenAI-compatible provider chosen from configuration (OrcaRouter, local Ollama), prompted-output fallback |
| 9 | `workout-tracker` | Workout agent drafting plans, immutable saved plans with revocable tracker links, anonymous mobile tracker, insights page |
| 10 | `cv-editing` | Edit and version the candidate profile on the CV page: manual sections, grounded AI rewrite proposals with credits, preview, history and restore, two-page warning |
| 11 | `company-context` | Company context for screening |
| 12 | `evaluations-and-observability` | Logfire run tracing, Pydantic Evals suite |
| 13 | `production-hardening` | Rate limits, security headers, security review, Playwright E2E, v0.1.0 |

## Known limitations (by design, v1)

- Single backend instance: live streams and rate limits are in-process.
- Reloading the page during a run shows the persisted state (the finished result), not the live stream.
- Logout clears the cookie; a copied token stays valid until expiry (short TTL, token versioning).
- One candidate profile per deployment.

## License

[MIT](LICENSE). Portions of the frontend are adapted from
[vercel/chatbot](https://github.com/vercel/chatbot) (Apache-2.0); vendored Claude Code skills from
[obra/superpowers](https://github.com/obra/superpowers) (MIT). See notices in the respective folders.
