# Design: foundation

## Context

Greenfield repository. Architecture: [docs/architecture.md](../../../docs/architecture.md),
ADR 0001 (modular monolith), ADR 0003 (PostgreSQL/storage), ADR 0005 (topology). The root
`.env` (gitignored; Claude Code is denied access to it) and `.env.example` already exist and
define the variable names to use. A pre-existing root `.venv` symlink (Python 3.15) belongs
to the user and must not be touched; the backend uses `backend/.venv`.

## Goals / Non-Goals

**Goals:** runnable skeleton, reproducible tooling, CI that proves real checks ran.
**Non-Goals:** any domain feature; Playwright (added with the first UI flows to test).

## Decisions

- **Python 3.13** (`.python-version`, `requires-python = ">=3.13,<3.14"`, `python:3.13-slim`).
  Stable wheels for asyncpg/argon2; 3.15 on the host is too new. **uv** with committed `uv.lock`.
- **Backend deps**: fastapi, uvicorn[standard], pydantic-settings, sqlalchemy[asyncio] 2.x,
  asyncpg, alembic, `logfire[fastapi,sqlalchemy,httpx]`, jinja2. Dev: pytest, pytest-asyncio,
  httpx, ruff, pyright. (Pydantic AI and argon2/JWT arrive with the changes that use them.)
- **Settings**: one `Settings(BaseSettings)` in `app/core/settings.py`,
  `model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")`, secrets
  as `SecretStr`, `database_url` computed from `POSTGRES_*`. Cached `get_settings()`
  dependency so tests can override.
- **`Settings` declares every backend variable in `.env.example` from day one** (JWT, credits,
  `AGENT_*`, `EVAL_*`, rate limits, Logfire…) with typed defaults; later changes start *using*
  fields rather than adding them. Required secrets (`JWT_SECRET_KEY`, `POSTGRES_PASSWORD`) have no
  default. `ANTHROPIC_API_KEY` is optional at startup and only required when a real Anthropic run starts.
- **Env drift test**: parses `.env.example` keys and compares to `Settings.model_fields`
  (uppercased) plus an explicit allow-list of non-backend keys (`BACKEND_INTERNAL_URL`,
  `NEXT_PUBLIC_*`). It never reads `.env`.
- **Hermetic tests**: tests never load the developer's `.env` (which also holds real secrets that
  Claude Code must not access). Tests construct `Settings(_env_file=None, **values)` or use a
  `settings` override fixture; app tests override the `get_settings` dependency. CI supplies dummy,
  non-secret values for required settings through the job environment.
- **`.env` access**: Claude Code is denied reading/writing `.env`; shell rules match any path
  containing `.env`, including `.env.example`. Read `.env.example` with the Read tool.
- **Telemetry baseline**: `logfire.configure(send_to_logfire="if-token-present",
  service_name=..., environment=...)`, `instrument_fastapi(app, capture_headers=False,
  excluded_urls="/api/v1/health/.*")`, `instrument_sqlalchemy(engine=...)`. Standard
  `logging` routed through Logfire's handler, console output when no token.
- **Errors**: `AppError(code, status, title, detail)` hierarchy in `core/errors.py`; exception
  handlers map `AppError`, `RequestValidationError` (422), `HTTPException` and `Exception` to
  problem+json.
- **Alembic**: async `env.py`, naming conventions for constraints, baseline revision enabling
  `citext` extension. CI runs `alembic upgrade head`, `alembic check` (model/migration drift)
  and `alembic downgrade base` + `upgrade head` round-trip.
- **Container start**: backend entrypoint runs `alembic upgrade head` then
  `uvicorn app.main:app --host 0.0.0.0 --port 8000` (single worker, see ADR 0005).
- **Frontend**: `create-next-app` (Next.js 16, TS, ESLint, Tailwind v4, App Router, `src/`),
  `output: "standalone"`, shadcn/ui init. `src/app/api/[...path]/route.ts` proxies all
  methods to `BACKEND_INTERNAL_URL/api/...` with `cache: "no-store"`, `duplex: "half"`,
  streaming `Response(upstream.body)`, forwarding `cookie`, `origin`, `content-type`,
  `accept`, `x-forwarded-for` and returning `set-cookie`; `export const dynamic = "force-dynamic"`.
- **Visual identity** (via the Frontend Design plugin): neutral warm-paper background,
  ink-dark text, one restrained accent (deep teal), a serif display face for headings
  (e.g. "Newsreader") with a clean sans for UI ("Inter Tight"/"Geist"), generous spacing,
  hairline borders instead of heavy cards. No purple gradients, robot imagery or glow effects.
- **CI** (`.github/workflows/ci.yml`, triggers: `pull_request`, `push` to `main`): jobs
  `backend` (uv sync --frozen, ruff check, ruff format --check, pyright, pytest -m "not integration"),
  `backend-integration` (postgres:17 service, migration checks, pytest -m integration),
  `frontend` (npm ci, lint, `tsc --noEmit`, build), `docker` (build both images, no push).
  Concurrency group cancels superseded runs.
- **Branch protection** via `gh api` after the first green run: require PR, require the four
  checks, disallow force-push. (Admin bypass left enabled so a solo maintainer is never locked out.)

## Risks / Trade-offs

- [SSE buffering through the proxy] → proven early by the stream-check task in Docker.
- [OneDrive-synced working directory causing file locks on `node_modules`/`.venv`] → documented;
  recommend moving the repo outside OneDrive.
- [Windows CRLF] → `.gitattributes` with `* text=auto eol=lf`; shell scripts forced LF.

## Migration Plan

Not applicable (new project).
