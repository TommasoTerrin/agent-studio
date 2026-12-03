# Tasks

## 1. Data model

- [ ] 1.1 Create branch `feat/auth-credits`; add SQLAlchemy models `User`, `CreditWallet`, `CreditTransaction` and an Alembic revision with the constraints and indexes from design.md; verify `alembic upgrade head`, `alembic check` and downgrade/upgrade round trip

## 2. Authentication backend (TDD)

- [ ] 2.1 Implement password hashing and JWT helpers in `core/security.py` with unit tests (hash verify, expiry, tampering, token_version mismatch); verify tests pass
- [ ] 2.2 Implement CSRF Origin middleware with tests for allowed origin, foreign origin, missing headers and safe methods; verify tests pass
- [ ] 2.3 Implement register/login/logout/me endpoints and `AuthService` with integration tests covering every `user-auth` scenario (including duplicate email in different case and deactivated user); verify tests pass
- [ ] 2.4 Implement `get_current_user`/`require_admin` dependencies and an ownership test helper; verify 401/403 tests pass
- [ ] 2.5 Implement the admin CLI (`create-admin`, `promote`) with a test using an isolated database; verify the command promotes a user

## 3. Credit ledger backend (TDD)

- [ ] 3.1 Implement `CreditService.open_wallet` and wire it into registration in one transaction; verify the "New user balance" scenario test
- [ ] 3.2 Implement `debit_for_run` (conditional update + ledger) with tests for sufficient/insufficient balance; verify nothing is written on insufficiency
- [ ] 3.3 Write the concurrency integration test (10 parallel debits on balance 1) and make it pass; verify it passes 20 consecutive runs (`pytest --count` or a loop)
- [ ] 3.4 Implement `refund_run` with idempotency tests (double refund, refund without debit); verify tests pass
- [ ] 3.5 Implement `grant` plus `POST /api/v1/admin/credit-grants` (admin only, idempotent replay, unknown email 404) with tests; verify tests pass
- [ ] 3.6 Implement `GET /api/v1/credits` with pagination and owner scoping tests; add the ledger reconciliation invariant test over random operation sequences; verify tests pass

## 4. Web session UI

- [ ] 4.1 Build sign-up and sign-in pages (frontend-design skill, shadcn form components, inline errors) posting through the `/api` proxy; verify manually against the running backend in Docker
- [ ] 4.2 Build the protected `(app)` layout with server-side session check and redirect, header with email, credit balance, repo link and sign-out; verify redirect when anonymous and the 10-credit balance after sign-up
- [ ] 4.3 Remove the foundation stream-check demo page from navigation (keep the endpoint dev-only); verify `npm run lint`, typecheck and build pass

## 5. Delivery

- [ ] 5.1 Update README (auth, credits, admin CLI usage) and verify the documented commands work as written
- [ ] 5.2 Run the full local verification (ruff, format check, pyright, unit + integration tests, frontend lint/typecheck/build, `docker compose up` smoke check) and record the outputs for the PR body; then run the final review (`/code-review` with Sonnet or Opus) on the branch diff and fix its findings; verify all checks are green locally after the fixes

## Workflow follow-up

Single CI run per change (see docs/development-workflow.md):

- Archive locally: `/openspec-archive-change identity-and-credits`, then commit `docs(openspec): archive identity-and-credits`.
- Push once, open the PR with `gh pr create`, wait with `gh pr checks --watch`; if red, fix locally, re-run the failing check, push and wait again.
- Squash-merge with `gh pr merge --squash --delete-branch`, then `git switch main && git pull`.
