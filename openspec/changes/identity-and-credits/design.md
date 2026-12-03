# Design: identity-and-credits

## Context

Builds on `foundation`. Credit design is fixed by ADR 0004; topology and cookies by ADR 0005.
Recommended implementation setting: Sonnet at **high** effort for the credit service and
concurrency tests (subtle correctness).

## Goals / Non-Goals

**Goals:** correct auth and credit primitives with integration tests on real PostgreSQL; a
usable signed-in shell in the UI.
**Non-Goals:** token revocation lists, refresh tokens, password reset, admin UI.

## Decisions

- **Hashing**: `pwdlib[argon2]` (Argon2id, maintained by the FastAPI ecosystem) — or
  `argon2-cffi` directly if pwdlib lags Python 3.13 wheels. Rehash-on-login when parameters change.
- **JWT**: `pyjwt`, HS256, claims `sub` (user id), `iat`, `exp`, `ver` (user `token_version`).
  Including `token_version` lets "deactivate user" / future "sign out everywhere" invalidate
  tokens by incrementing a column — cheap, no revocation table. Logout itself only clears the
  cookie (documented limitation: a stolen token stays valid until expiry or version bump).
- **Cookie** name `agent_studio_session`; set/cleared by FastAPI responses; the Next proxy passes
  `Set-Cookie` through untouched.
- **CSRF**: middleware on `/api/v1/*` for unsafe methods comparing `Origin`/`Referer` origin to
  `APP_BASE_URL`. Applies to all unsafe routes including login/register (login CSRF).
- **Current user dependency**: `get_current_user` reads cookie → decodes JWT → loads active user
  → 401 otherwise. `require_admin` builds on it.
- **Email**: `citext` column + lowercase normalisation; `email-validator` via Pydantic `EmailStr`.
- **CreditService** (`modules/credits/service.py`), all methods take an `AsyncSession` and run
  inside the caller's transaction (caller commits), so run creation and debit share one transaction:
  - `open_wallet(user, grant)` — insert wallet + `signup_grant` (key `signup:<user_id>`).
  - `debit_for_run(user_id, run_id, cost)` — conditional `UPDATE ... RETURNING`; raises
    `InsufficientCredits`; inserts `run_debit` (key `run:<id>:debit`).
  - `refund_run(run_id)` — reads the run's debit entry; `INSERT ... ON CONFLICT (idempotency_key)
    DO NOTHING RETURNING id` for `run:<id>:refund`; updates the wallet only if a row returned.
  - `grant(user_id, amount, reason, key, actor_id)` — `admin_grant`; on key conflict returns the
    existing entry.
  - `balance(user_id)`, `history(user_id, page)`.
- **Tests**: integration tests per spec scenario; the concurrency test opens N independent
  sessions and runs debits with `asyncio.gather`, asserting exactly one success. A property-style
  test performs random operation sequences and checks the reconciliation invariant.
- **Admin CLI**: `uv run python -m app.cli create-admin --email ... ` (prompts for password via
  `getpass`, never as an argument) and `promote --email ...`.
- **Frontend**: route group `(auth)` with `/sign-in`, `/sign-up`; route group `(app)` with a layout
  that server-side fetches `/api/v1/auth/me` (forwarding the cookie to `BACKEND_INTERNAL_URL`) and
  redirects on 401. Client state: a tiny `useSession()` hook (SWR or React Query is unnecessary;
  `fetch` + React context, revalidated after runs). Forms with shadcn `Form`/`Input`, zod for
  client-side shape checks mirroring backend limits (backend remains authoritative).
- **Contact links** in the header come from the public profile endpoint added in `prospect-agent`;
  until then, the header renders the repository link only (the contact slot is filled when that
  endpoint exists — no hardcoded personal data).

## Risks / Trade-offs

- [Stateless JWT cannot be revoked instantly on logout] → short TTL + `token_version`; documented.
- [In-process rate limiting arrives later] → login brute force is mitigated in `production-hardening`;
  Argon2 cost already slows attempts.

## Migration Plan

Alembic revision adding `users`, `credit_wallets`, `credit_transactions` with constraints:
`CHECK (balance >= 0)`, `UNIQUE (idempotency_key)`, index `(user_id, created_at DESC)`.
`credit_transactions.run_id` is a nullable UUID **without** a foreign key in this revision because
`agent_runs` does not exist yet; `chat-and-artifacts` adds the FK. Until then, debit/refund are
exercised at service level with generated run ids.
