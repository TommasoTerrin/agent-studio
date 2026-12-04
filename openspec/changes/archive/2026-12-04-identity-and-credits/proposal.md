# Proposal: identity-and-credits

## Why

Agent runs cost money, so every run must belong to an authenticated user and be paid for
with credits that cannot be double-spent. Identity and the credit ledger are prerequisites
for the agent runtime and must be correct under concurrency from day one.

## What Changes

- User registration, login, logout and current-user endpoints; Argon2id password hashing;
  JWT session in an `HttpOnly` cookie; CSRF `Origin` check on unsafe methods.
- Roles `user` and `admin`; an admin bootstrap CLI command (no self-service admin).
- Credit wallet + immutable ledger with an initial grant on registration (default 10),
  atomic debit/refund primitives for runs (used by `chat-and-artifacts`), admin-only grants,
  and a credit history endpoint.
- Frontend: sign-up and sign-in pages, authenticated app layout with user menu and live
  credit balance, sign-out, route protection based on `GET /auth/me`.

Out of scope: password reset, email verification, OAuth, payments, admin UI (CLI + API only).

Depends on: `foundation`.

## Capabilities

### New Capabilities
- `user-auth`: accounts, sessions, roles, CSRF protection and resource ownership rules.
- `credit-ledger`: balances, ledger movements, grants, debits, refunds and their guarantees.
- `web-session`: the browser experience for signing up, signing in, seeing identity and credits, and signing out.

### Modified Capabilities
(none)

## Impact

New tables `users`, `credit_wallets`, `credit_transactions` (Alembic migration); new
endpoints under `/api/v1/auth`, `/api/v1/credits`, `/api/v1/admin`; new deps `argon2-cffi`
(or `pwdlib[argon2]`) and `pyjwt`; frontend auth pages and app layout.
