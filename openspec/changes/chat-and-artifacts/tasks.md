# Tasks

## 1. Persistence

- [x] 1.1 Create branch `feat/chat-artifacts`; add models and Alembic revision for `conversations`, `messages`, `agent_runs` (incl. partial unique index), `artifacts`, and the ledger FK; verify upgrade, `alembic check` and round trip

## 2. Conversations backend (TDD)

- [x] 2.1 Implement `ConversationService` and endpoints (create, list, get with messages) with integration tests for ownership (404), ordering, pagination and title rules; verify tests pass

## 3. Artifacts backend (TDD)

- [x] 3.1 Implement `ArtifactStorage` protocol and `LocalArtifactStorage` (atomic writes, containment check) with unit tests including traversal attempts; verify tests pass
- [x] 3.2 Implement artifact metadata/content/download endpoints with tests for headers (CSP, nosniff, disposition, filename sanitising) and ownership; verify tests pass

## 4. Run lifecycle (TDD)

- [x] 4.1 Implement `RunService.start` (single transaction: validate, user message, run, debit, title) with tests for accepted run (200 stream), 402, 404, 422 and nothing persisted on failure; verify tests pass
- [x] 4.2 Implement the one-active-run rule (409 `run_in_progress`) with a concurrent double-submit test; verify exactly one debit
- [x] 4.3 Implement `RunExecutor` with channels and finalisation (success persistence; failure + refund) using the `test` model and a failing FunctionModel; verify success and each failure code leave consistent run, ledger, artifact and messages
- [x] 4.4 Add `language` (short BCP 47 code) to `ProspectReport` and use it for `<html lang>` in the renderer with an `en` fallback; tests for `it`, `en` and an invalid code; verify tests pass
- [x] 4.5 Add the client-disconnect test (stream cancelled mid-run, run still succeeds and persists); verify it passes
- [x] 4.6 Implement startup recovery of interrupted runs with an integration test; verify refund and failure message are written once even if recovery runs twice
- [x] 4.7 Implement `GET /api/v1/runs/{id}` with ownership and no-internal-details tests; verify tests pass

## 5. Streaming

- [x] 5.1 Implement the UI Message Stream encoder with contract tests asserting exact chunk sequences for success, failure and keep-alive; verify tests pass
- [x] 5.2 Wire the SSE response to `POST /conversations/{id}/messages`; verify with `curl -N -H "Origin: http://localhost:3000"` (plus the session cookie; without Origin the CSRF check returns 403) through the Next.js proxy in Docker that chunks arrive incrementally and end with `[DONE]`

## 6. Chat workspace UI

- [x] 6.1 Add `ai@7`/`@ai-sdk/react@4`, `streamdown`; port selected vercel/chatbot components with attribution (`THIRD_PARTY_NOTICES.md`); verify lint/typecheck/build pass
- [x] 6.2 Build the sidebar with conversation history and "New prospect"; verify navigation between conversations with persisted messages
- [x] 6.3 Build the brief composer (validation, cost and balance display, prefill from previous brief) and wire `useChat` with the custom request body; verify a run streams in the browser using `AGENT_MODEL=test`
- [x] 6.4 Render assistant messages with status phases, streamed text and artifact cards; handle 402/409/422/failure states with clear copy; refresh balance after runs; verify each state manually
- [x] 6.5 Build the artifact preview panel (sandboxed iframe, download, print); verify print-to-PDF in Chromium and Firefox and record any fallback used
- [x] 6.6 Polish with the frontend-design skill: responsive layout at 375px and desktop, focus states, empty states, loading skeletons; verify by screenshots saved to `docs/images/`

## 7. End-to-end verification

- [x] 7.1 With a real `ANTHROPIC_API_KEY` configured by the user, run the full critical journey in Docker (register → 10 credits → brief → streaming → artifact preview/download/print → balance 9); verify and record in the PR
- [x] 7.2 Verify persistence across `docker compose restart` (conversation, messages, run, artifact) and that a second user cannot access the first user's conversation, run or artifact (404)

## 8. Delivery

- [x] 8.1 Update README (usage walkthrough, screenshots) and verify instructions as written
- [ ] 8.2 Run the full local verification (ruff, format check, pyright, unit + integration tests, frontend lint/typecheck/build, `docker compose up` smoke check) and record the outputs for the PR body; then run the final review (`/code-review` with Sonnet or Opus) on the branch diff and fix its findings; verify all checks are green locally after the fixes

## Workflow follow-up

Single CI run per change (see docs/development-workflow.md):

- Archive locally: `/openspec-archive-change chat-and-artifacts`, then commit `docs(openspec): archive chat-and-artifacts`.
- Push once, open the PR with `gh pr create`, wait with `gh pr checks --watch`; if red, fix locally, re-run the failing check, push and wait again.
- Squash-merge with `gh pr merge --squash --delete-branch`, then `git switch main && git pull`.
