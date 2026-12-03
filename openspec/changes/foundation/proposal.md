# Proposal: foundation

## Why

Every later slice needs a runnable skeleton: backend and frontend projects, PostgreSQL with
migrations, Docker Compose, configuration loading and a CI pipeline that gates pull
requests. Establishing these first keeps `main` runnable and verifiable from the start.

## What Changes

- Backend project (`backend/`, Python 3.13, uv): FastAPI app factory, pydantic-settings
  `Settings` loaded from `.env`, structured logging with optional Logfire (FastAPI +
  SQLAlchemy instrumentation when `LOGFIRE_TOKEN` is set), async SQLAlchemy engine, Alembic
  baseline migration, RFC 9457 problem+json error responses, health endpoints.
- A development-only SSE check endpoint used to prove streaming works end-to-end through the
  Next.js proxy inside Docker before the chat is built.
- Frontend project (`frontend/`, Next.js 16, React 19, TypeScript, Tailwind v4, shadcn/ui):
  app shell with the product's visual identity and the runtime `/api/*` proxy route handler.
- `docker-compose.yml` (postgres, backend, frontend) with health checks, persistent volumes
  (`pgdata`, `artifacts`) and migrations applied on backend start.
- GitHub Actions CI: backend lint/format/type/tests (unit + integration with a PostgreSQL
  service), migration check, frontend lint/typecheck/build, Docker image builds; an
  env-drift check keeping `.env.example` in sync with `Settings`.
- `main` branch protection requiring the CI checks.

Out of scope: users, credits, agents, chat, Playwright E2E (later changes).

Depends on: none.

## Capabilities

### New Capabilities
- `platform-runtime`: service health/readiness, configuration validation at startup,
  uniform error format, and the development streaming check.

### Modified Capabilities
(none)

## Impact

New `backend/`, `frontend/`, `docker-compose.yml`, `.github/workflows/ci.yml`. Root `.env`
is consumed by Compose and the backend. No existing code is affected.
