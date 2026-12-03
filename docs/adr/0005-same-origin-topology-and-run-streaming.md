# ADR 0005 — Same-origin web topology and decoupled run streaming

- Status: Accepted
- Date: 2026-12-03

## Context

The browser talks to a Next.js app; FastAPI is the only application backend and must
own authentication (HttpOnly cookies), credits and agent execution. The chat UI uses the
Vercel AI SDK (`useChat`, AI SDK 7), which consumes the **UI Message Stream protocol**
over SSE. Agent runs can take minutes; a client disconnect must not leave credits or runs
in an inconsistent state.

## Decision

**Topology.** The browser only talks to the Next.js origin. A Next.js route handler,
`app/api/[...path]/route.ts`, forwards `/api/*` to FastAPI (`BACKEND_INTERNAL_URL`, read at
runtime) and streams the response body through unchanged. It forwards cookies, `Origin`
and `Content-Type`, and passes `Set-Cookie` back. It contains no business logic.
Consequences: first-party `HttpOnly; SameSite=Lax` cookies, **no CORS**, no tokens in
JavaScript. CSRF is mitigated by SameSite plus an `Origin` check on unsafe methods.

Next.js `rewrites` were rejected because standalone builds resolve the destination at
build time and external rewrites carry a fixed proxy timeout.

**Streaming.** `POST /api/v1/conversations/{id}/messages` validates the brief, creates the
run and debits the credit in one transaction, then starts the agent in a background
`asyncio` task owned by `RunExecutor`. The task publishes events to an in-memory per-run
channel; the HTTP response is an SSE stream that subscribes to that channel and encodes
events as UI Message Stream v1 chunks (`start`, `data-run`, `text-*`, `data-artifact`,
`error`, `finish`, `[DONE]`) with header `x-vercel-ai-ui-message-stream: v1` and periodic
comment heartbeats. If the client disconnects, the run continues and its result is
persisted. Finalisation (success persistence, or failure + refund) always executes.

## Alternatives considered

- **CORS + cross-origin cookies** (`SameSite=None`): more CSRF surface and configuration.
- **Bearer tokens in localStorage**: XSS-exfiltratable; rejected by the brief.
- **Run inside the request generator**: a disconnect cancels the run mid-flight.
- **Durable queue (Celery/Redis)**: not justified by current load; `RunExecutor` is the seam
  where a queue could be introduced, and stale-run recovery covers process crashes.
- **Pydantic AI `VercelAIAdapter`**: see ADR 0002.

## Consequences

- Live streams are bound to the process that runs the agent (single backend instance in v1).
  Reloading the page shows persisted results instead of resuming the live stream.
- The encoder is a small, contract-tested module; protocol upgrades touch only it.
