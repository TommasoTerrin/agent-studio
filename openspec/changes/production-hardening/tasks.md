# Tasks

## 1. Request protection (TDD)

- [ ] 1.1 Create branch `chore/production-hardening`; implement the sliding-window limiter and auth/run dependencies with unit tests (window rollover, per-key isolation) and integration tests (429 + `Retry-After`, no debit on limited run); verify tests pass
- [ ] 1.2 Implement trusted-proxy client IP resolution (`TRUSTED_PROXY_IPS` added to settings and `.env.example`) with spoofing tests; verify the env-drift test still passes
- [ ] 1.3 Implement the 64 KiB body limit middleware with tests (Content-Length and chunked); verify 413 and nothing persisted
- [ ] 1.4 Add backend and Next.js security headers; verify with tests (backend) and by inspecting response headers and the browser console for CSP violations (frontend production build)

## 2. Security review

- [ ] 2.1 Review every endpoint against the checklist in `docs/security.md` (auth, ownership 404, CSRF, rate limit, error leakage, logging); fix findings with tests; verify the checklist is complete with no open high-severity items

## 3. End-to-end tests

- [ ] 3.1 Add Playwright (`@playwright/test`, Chromium) with config, `data-testid` selectors and a compose CI override (`AGENT_MODEL=test`, small initial grant); verify `npx playwright test` runs locally against `docker compose up`
- [ ] 3.2 E2E: sign up → workspace shows email and initial credits; verify green
- [ ] 3.3 E2E: submit a brief → streamed assistant text appears → artifact preview renders → balance decremented; verify green
- [ ] 3.4 E2E: exhaust credits → submit → insufficient-credit message and no new assistant message; verify green
- [ ] 3.5 Add the `e2e` CI job (compose up --wait, Playwright, report artifact on failure) and add it to required checks; verify it passes on the PR

## 4. Documentation and release

- [ ] 4.1 Complete README (overview, screenshots/GIF, features, architecture diagram, stack, structure, local/Docker setup, env vars, migrations, testing, evals, Logfire with trace placeholder, ADR links, limitations and future work); verify every command by running it
- [ ] 4.2 Review CLAUDE.md and docs for accuracy against the final code; verify no stale commands or paths
- [ ] 4.3 Run full verification; push, open PR, get all CI jobs green via `gh pr checks`, run `/openspec-archive-change` on the branch and push (CI green again), then squash-merge, sync `main`, tag `v0.1.0` and create a GitHub release with `gh release create`

## Workflow follow-up

- On the feature branch, after CI is green and before squash-merge: run `/openspec-archive-change production-hardening`, commit, push, wait for CI (see docs/development-workflow.md).
