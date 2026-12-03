# Design: chat-and-artifacts

## Context

Builds on `identity-and-credits` (CreditService, auth deps) and `prospect-agent` (registry, agent
contract, renderer). Topology and streaming model fixed by ADR 0005; credits by ADR 0004; storage by ADR
0003. Recommended implementation setting: Sonnet at **high** effort for the run lifecycle and streaming.
AI SDK is **v7** (`ai@7`, `@ai-sdk/react@4`); AI Elements moved to shadcn patterns.

## Goals / Non-Goals

**Goals:** the complete critical journey; exactly-once billing semantics; a polished chat UI.
**Non-Goals:** resumable live streams across reloads, multi-instance streaming, conversation editing.

## Decisions

### Backend

- **Models/migration**: `conversations`, `messages (UNIQUE(conversation_id, seq))`, `agent_runs` (status
  check constraint, partial unique index `ux_agent_runs_active_user ON agent_runs(user_id) WHERE status IN
  ('pending','running')`), `artifacts (UNIQUE(run_id))`; add FK `credit_transactions.run_id`.
  Indexes: `conversations(user_id, updated_at DESC)`, `agent_runs(conversation_id)`.
- **Request contract** (`POST /conversations/{id}/messages`): `{ "id": "<client message id>",
  "message": UIMessage (user, parts), "input": <agent input object> }`. The structured `input` is
  authoritative; the frontend also renders a text summary of the brief as the user message part. Built in
  the client via `prepareSendMessagesRequest`.
- **RunService.start(user, conversation_id, payload)**: in one transaction — load owned conversation
  (404), resolve agent, validate input (`input_model`, 422), insert user message (next seq via
  `SELECT max(seq) ... FOR UPDATE` on the conversation row), insert run `running`, `CreditService.debit_for_run`
  (402), set title if first brief; commit. `IntegrityError` on the partial index → 409 `run_in_progress`.
- **RunExecutor**: process-wide object on `app.state` holding `dict[run_id, RunChannel]` and a set of
  strong task references. `launch(run_id)` creates the channel and `asyncio.create_task(self._run(...))`.
  `_run`: new DB session; `AgentRunContext(emit=channel.publish)`; `await agent.execute(...)` inside
  `try/except`; finalisation wrapped in `asyncio.shield` and its own transaction:
  success → render already done by agent definition, `storage.put`, artifact row, run `succeeded`
  (output JSON, usage, model, ended_at), assistant message parts `[text, data-artifact]`;
  failure → run `failed` (error code + safe message), `CreditService.refund_run`, assistant message with
  error text. Then `channel.close()`. Channel buffers all events so a subscriber that attaches slightly late
  replays from the start.
- **Stream encoder** (`modules/runs/stream.py`): pure functions mapping run events to UI Message Stream v1
  chunks (`start`, `start-step`, `data-run`, `text-start/delta/end`, `data-artifact`, `error`, `finish-step`,
  `finish`) plus `[DONE]`; text deltas are computed by diffing successive `opportunity_summary` snapshots.
  Keep-alive `: ping\n\n` every 10 s when idle. Headers: `content-type: text/event-stream`,
  `cache-control: no-cache, no-transform`, `x-accel-buffering: no`, `x-vercel-ai-ui-message-stream: v1`.
  Contract tests assert exact chunk sequences. Pydantic AI's Vercel `response_types` models may be reused for
  serialisation if they match AI SDK 7; otherwise plain dicts.
- **Disconnect**: the SSE generator only unsubscribes; the task keeps running.
- **Recovery**: FastAPI lifespan calls `RunService.recover_interrupted()` before serving.
- **Artifacts**: `ArtifactStorage` Protocol (`put(key, bytes) -> StoredObject`, `open(key) -> bytes`,
  `delete(key)`), `LocalArtifactStorage(root)` with resolved-path containment check and atomic write
  (temp file + `os.replace`). Content endpoint headers: `Content-Security-Policy: default-src 'none';
  style-src 'unsafe-inline'; img-src data:; font-src data:; frame-ancestors 'self'; form-action 'none';
  base-uri 'none'`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`.
- **Testing the lifecycle**: integration tests with the `test` model and a FunctionModel that fails on
  demand; a test that cancels the client stream mid-run and asserts the run still succeeds; a test that
  inserts a `running` run, calls recovery and asserts refund; a concurrency test for double submit.

### Frontend

- **Reuse**: adapt from vercel/chatbot (commit `a8989b5`, Apache-2.0) the sidebar/history, message list,
  message rendering and layout shell; rewrite the chat hook against our API; drop Auth.js, Drizzle, Blob,
  model selector, votes, editor artifacts and `proxy.ts`. Use shadcn AI Elements patterns (Chat, Message,
  Prompt Input → replaced by a brief form) and `streamdown` for markdown text. Record provenance and the
  Apache-2.0 notice in `frontend/THIRD_PARTY_NOTICES.md` and file headers of adapted components.
- **useChat** (`@ai-sdk/react` v4): `useChat<StudioMessage>({ id: conversationId, messages: initial,
  transport: new DefaultChatTransport({ api: \`/api/v1/conversations/${id}/messages\`, credentials:
  'same-origin', prepareSendMessagesRequest }) , onData, onError, onFinish })`, where `StudioMessage` types
  `data-run` and `data-artifact`. `onFinish` revalidates the session balance and sidebar.
  Non-2xx responses (402/409/422) surface via `onError`; the hook reads the problem+json body to show the
  right message.
- **Preview**: `<iframe sandbox="allow-same-origin allow-modals" src="/api/v1/artifacts/{id}/content">`
  (no `allow-scripts`). Print calls `iframe.contentWindow.print()`; verify in Chromium and Firefox early —
  fallback: open the content URL in a new tab with an instruction to use the browser's print.
- **Routes**: `/(app)/c/new` creates a conversation then navigates to `/(app)/c/[id]`; server component
  loads the conversation (cookie forwarded) and passes initial messages to the client chat component.

## Risks / Trade-offs

- [In-memory channels limit streaming to one backend process] → documented; persistence still correct.
- [Partial unique index blocks a user if a run is stuck] → recovery on startup + `AGENT_TIMEOUT_SECONDS`
  bound every run.
- [Same-origin iframe could run scripts if CSP failed] → no `allow-scripts` in sandbox and CSP
  `script-src 'none'`: two independent layers.

## Migration Plan

One Alembic revision adding the four tables and the ledger FK; reversible.
