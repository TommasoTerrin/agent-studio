# Agent Studio

> A personal job-application kit (the candidate is the only user, see ADR 0006): it renders a
> structured candidate profile as a two-page CV, and its first agent, **Prospect Generator**, turns a job
> description into a grounded, printable report explaining why a candidate fits an opportunity —
> and where they don't.

**Status: design complete, implementation in progress.** The architecture, ADRs and OpenSpec changes
are in place; features land as one pull request per change (see [Roadmap](#roadmap)). This README is
updated as each slice is merged — nothing below claims to work before it does.

## What it does

1. A user signs up and receives 10 credits.
2. They open a Prospect Generator conversation and submit an opportunity brief (company, role,
   job description, notes).
3. FastAPI checks and debits a credit, then runs a Pydantic AI agent against a structured candidate
   profile. Progress streams live into the chat.
4. The agent returns a validated structured report; every claimed match must cite evidence ids that
   exist in the profile, otherwise the model is asked to correct itself.
5. The report is rendered deterministically to HTML (Jinja2), stored, previewed inline, downloadable,
   and printable to PDF from the browser.
6. Failed runs are refunded exactly once.

The candidate profile is deployment configuration. This repository ships a **fictional** profile;
see [Use your own profile](#use-your-own-profile).

## Architecture

```mermaid
flowchart LR
  B[Browser] -- HTTPS, cookies, SSE --> F[Next.js frontend<br/>UI + /api proxy]
  F -- /api/v1 --> A[FastAPI backend<br/>auth · credits · runs · artifacts]
  A --> P[(PostgreSQL)]
  A --> V[[Artifact volume]]
  A -- Pydantic AI --> M[Anthropic API<br/>pluggable provider]
  A -. OTel .-> L[Logfire]
```

- Modular monolith: thin routers, business services, isolated `agents/` package ([ADR 0001](docs/adr/0001-modular-monolith.md)).
- Pydantic AI with a pluggable model provider; Anthropic is the default ([ADR 0002](docs/adr/0002-pydantic-ai-pluggable-provider.md)).
- PostgreSQL only; HTML artifacts on a volume behind a storage interface ([ADR 0003](docs/adr/0003-postgres-and-local-artifact-storage.md)).
- Transactional credit wallet + immutable ledger, race-free debits, idempotent refunds ([ADR 0004](docs/adr/0004-transactional-credit-ledger.md)).
- Same-origin topology, HttpOnly cookie auth, runs decoupled from the SSE stream ([ADR 0005](docs/adr/0005-same-origin-topology-and-run-streaming.md)).

Details and diagrams: [docs/architecture.md](docs/architecture.md).

## Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.13, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2 (async), Alembic, Jinja2 |
| Agents | Pydantic AI, Pydantic Evals, Anthropic (`claude-opus-5-5` default, configurable) |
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
cp .env.example .env     # then fill POSTGRES_PASSWORD and JWT_SECRET_KEY (ANTHROPIC_API_KEY is needed from the prospect-agent change on)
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

## Accounts, credits and admin

- **Sign up / sign in** at `/sign-up` and `/sign-in`. The session is an `HttpOnly; SameSite=Lax` cookie set
  by FastAPI; unsafe requests must come from `APP_BASE_URL` (CSRF origin check). A new account gets
  `CREDITS_INITIAL_GRANT` credits (default 10), visible in the header.
- **Credits** are a wallet plus an immutable ledger. `GET /api/v1/credits` returns the signed-in user's
  balance and ledger entries (newest first, `?page=1&page_size=20`, max 100). Only `CreditService` moves
  credits: debits are race-free, refunds and grants are idempotent.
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

After signing in you land on **New prospect** (`/c/new`):

1. Fill in the company, the role and the job description (optionally company context and tone
   instructions). Limits are enforced in the form and come from the agent's input schema; the form
   shows the run cost and your balance.
2. **Generate prospect** creates a conversation, charges one credit and streams the run: a status line
   (reading the brief, writing the document), the opportunity summary as it is produced, then an
   artifact card.
3. Select the card to open the preview next to the chat. **Download** saves the HTML file and **Print**
   opens the browser's print dialog for the document only, so you can save a PDF (A4). The preview is a
   sandboxed frame without scripts.
4. **Edit brief and run again** reopens the form prefilled with the previous brief. The sidebar lists
   your prospects (on a phone it sits behind the *Prospects* button); reloading or revisiting a
   conversation shows the persisted result.

With no credits, or while another run is active, submitting shows a clear message and nothing is
charged. A failed run is refunded and the chat says so.

![New prospect](docs/images/new-desktop.png)
![Run result with the document preview](docs/images/preview-desktop.png)

<img src="docs/images/chat-mobile.png" alt="Chat on a 375px screen" width="240"> <img src="docs/images/402-mobile.png" alt="Insufficient credits on a 375px screen" width="240">

To try the whole flow without an API key, set `AGENT_MODEL=test` in `.env` (a deterministic offline model
that builds the report from the fictional profile; it is refused when `ENVIRONMENT=production`).
This walkthrough was exercised in Chrome against the Compose stack with that setting, and once
end to end with a real Anthropic model.

## Use your own profile

1. Copy `backend/profiles/TEMPLATE.yaml` to `backend/profiles/private/<your-name>.private.yaml` and put
   your photo (and education badges) next to it in `backend/profiles/private/`. Both
   `profiles/private/` and `*.private.*` are gitignored and excluded from the Docker image.
2. Fill in every section (the template explains each field); give each experience, project and skill
   group a stable id, and each hidden detail an id like `exp-1.d1`.
3. Set `CANDIDATE_PROFILE_PATH=profiles/private/<your-name>.private.yaml` in `.env` and restart.
4. Check it without starting the stack:
   `uv run python -m app.cli validate-profile profiles/private/<your-name>.private.yaml` (from `backend/`).

The backend validates the profile at startup and refuses to start on errors (missing file, invalid YAML,
duplicate ids, a detail id without its parent prefix, a headline that is not an approved option, an
image path outside the profile directory). To try it without a
real modelTo try it without a
real model, from `backend/`:

```bash
AGENT_MODEL=test CANDIDATE_PROFILE_PATH=profiles/private/<your-name>.private.yaml \
  uv run python -m app.agents.prospect.cli --brief ../docs/examples/brief-ai-platform.yaml --out out.html
```

Open `out.html` in a browser; use the browser's print dialog (A4) to save a PDF.

![Generated prospect document](docs/images/prospect-document.png)

## Observability and evaluation

- Logfire traces every request and agent run (model, latency, tokens, retries) with prompt and profile
  content excluded by default. Example public trace: _placeholder — link will be added after a real run._
- Agent quality is measured with a Pydantic Evals dataset and mostly deterministic evaluators
  (grounding, gap detection, forbidden claims, completeness) plus one LLM judge. Real-model evals are run
  manually, never in CI.

## Roadmap

| # | OpenSpec change | Delivers |
|---|---|---|
| 1 | `foundation` | Backend/frontend skeleton, Docker Compose, migrations, CI |
| 2 | `identity-and-credits` | Auth (cookie JWT, CSRF), credit wallet + ledger, sign-in UI |
| 3 | `prospect-agent` | Candidate profile, agent registry, Prospect Generator, HTML document |
| 4 | `chat-and-artifacts` | Conversations, run lifecycle + refunds, SSE streaming, chat UI, preview/download/print |
| 5 | `cv-profile-and-template` | Candidate profile v2, printable two-page CV |
| 6 | `job-screening` | Candidate-side job screening replacing the prospect report |
| 7 | `tailored-summary` | Per-job tailored CV summary and headline |
| 8 | `company-context` | Company context for screening |
| 9 | `evaluations-and-observability` | Logfire run tracing, Pydantic Evals suite |
| 10 | `production-hardening` | Rate limits, security headers, security review, Playwright E2E, v0.1.0 |

## Known limitations (by design, v1)

- Single backend instance: live streams and rate limits are in-process.
- Reloading the page during a run shows the persisted state (the finished result), not the live stream.
- Logout clears the cookie; a copied token stays valid until expiry (short TTL, token versioning).
- One candidate profile per deployment.

## License

[MIT](LICENSE). Portions of the frontend are adapted from
[vercel/chatbot](https://github.com/vercel/chatbot) (Apache-2.0); vendored Claude Code skills from
[obra/superpowers](https://github.com/obra/superpowers) (MIT). See notices in the respective folders.
