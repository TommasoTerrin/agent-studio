# Tasks

## 1. Repository tooling

- [ ] 1.1 Check out branch `feat/foundation` (already on origin, created from `main`); add `.gitattributes` (`* text=auto eol=lf`) and `.editorconfig`; verify `git status` shows only intended files
- [ ] 1.2 Scaffold `backend/` with uv (Python 3.13, `.python-version`, `pyproject.toml` with ruff + pyright strict-ish config + pytest markers `unit`/`integration`), commit `uv.lock`; verify `uv sync` and `uv run python -V` report 3.13

## 2. Backend core

- [ ] 2.1 Implement `Settings` (pydantic-settings, `SecretStr` secrets, computed `database_url`, production guard against `AGENT_MODEL=test`) with unit tests for missing secret and production guard; verify tests pass and error messages contain no secret values
- [ ] 2.2 Add the env-drift test comparing `.env.example` keys with `Settings` fields plus the documented non-backend allow-list; verify it fails when a field is added without documentation, then passes
- [ ] 2.3 Implement problem+json error handling (`AppError`, 404, 422, 500) with tests; verify a forced exception yields a generic 500 body
- [ ] 2.4 Implement async engine/session dependency and Alembic (async env, naming conventions, baseline migration enabling `citext`); verify `alembic upgrade head` and `downgrade base` against local Postgres
- [ ] 2.5 Implement `/api/v1/health/live` and `/api/v1/health/ready` with integration tests (DB up → 200; DB unreachable → 503)
- [ ] 2.6 Configure telemetry baseline (logfire `if-token-present`, FastAPI + SQLAlchemy instrumentation, console fallback); verify app starts and logs locally with no token
- [ ] 2.7 Implement dev-only `/api/v1/system/stream-check` SSE endpoint (404 in production) with tests for both environments

## 3. Frontend shell

- [ ] 3.1 Scaffold `frontend/` (Next.js 16, TS, ESLint, Tailwind v4, App Router, `output: "standalone"`), init shadcn/ui; verify `npm run lint`, `npx tsc --noEmit` and `npm run build` succeed
- [ ] 3.2 Implement `src/app/api/[...path]/route.ts` streaming proxy (all methods, header forwarding, set-cookie passthrough, runtime `BACKEND_INTERNAL_URL`); verify `/api/v1/health/live` works through `npm run dev`
- [ ] 3.3 Establish visual identity with the frontend-design skill (fonts, color tokens, layout shell with header placeholder for user/credits, footer with repo link from `NEXT_PUBLIC_REPO_URL`); verify by screenshot at desktop and mobile widths
- [ ] 3.4 Add a temporary dev page that consumes `/api/v1/system/stream-check` and renders events as they arrive; verify incremental rendering in the browser

## 4. Containers

- [ ] 4.1 Write `backend/Dockerfile` (multi-stage, uv, non-root user, entrypoint runs migrations then uvicorn) and `frontend/Dockerfile` (multi-stage standalone, non-root); verify both `docker build` commands succeed
- [ ] 4.2 Write `docker-compose.yml` (postgres:17 with healthcheck and `pgdata` volume; backend with `artifacts` volume, healthcheck on `/health/ready`, `depends_on: service_healthy`; frontend on port 3000 depending on backend health; backend not published in production profile); verify `docker compose up` brings all three to healthy
- [ ] 4.3 Verify streaming through the full Docker topology: load the stream-check page via `http://localhost:3000` and confirm events render incrementally; record the result in the PR description
- [ ] 4.4 Verify persistence: `docker compose down` then `up` keeps the database (migration table present) and the artifacts volume

## 5. CI and repository settings

- [ ] 5.1 Write `.github/workflows/ci.yml` with jobs `backend`, `backend-integration` (postgres service, `alembic upgrade head`, `alembic check`, downgrade/upgrade round trip, integration tests), `frontend`, `docker`; verify locally with the same commands
- [ ] 5.2 Update README "Getting started" and CLAUDE.md commands if they diverged from reality; verify every documented command was executed once

## 6. Delivery

- [ ] 6.1 Run the full local verification (ruff, format check, pyright, unit + integration tests, frontend lint/typecheck/build, `docker compose up` smoke check) and record the outputs for the PR body; then run the final review (`/code-review` with Sonnet or Opus) on the branch diff and fix its findings; verify all checks are green locally after the fixes

## Workflow follow-up

Single CI run per change (see docs/development-workflow.md):

- Archive locally: `/openspec-archive-change foundation`, then commit `docs(openspec): archive foundation`.
- Push once, open the PR with `gh pr create`, wait with `gh pr checks --watch`; if red, fix locally, re-run the failing check, push and wait again.
- Squash-merge with `gh pr merge --squash --delete-branch`, then `git switch main && git pull`.
- After merge, enable branch protection on `main` requiring the CI checks via `gh api`; verify with `gh api repos/{owner}/{repo}/branches/main/protection`.
