# ADR 0004 — Transactional credit wallet with an immutable ledger

- Status: Accepted
- Date: 2026-12-03

## Context

Agent runs cost credits. Concurrent requests must never spend the same credit twice,
failed runs must be refunded exactly once, and every movement must be auditable.
Payments (e.g. Stripe) may later add credits, but must not own credit logic.

## Decision

- `credit_wallets(user_id PK, balance int CHECK (balance >= 0), updated_at)` holds the
  current balance; `credit_transactions` is an append-only ledger
  `(id, user_id, type, amount, balance_after, run_id NULL, idempotency_key UNIQUE, reason, created_at)`.
- Every movement happens in **one database transaction** that updates the wallet and
  inserts the ledger row. Invariant: `wallet.balance == SUM(ledger.amount)` per user.
- **Debit** uses a single conditional statement, which is atomic under PostgreSQL row
  locking without an explicit `SELECT ... FOR UPDATE`:
  `UPDATE credit_wallets SET balance = balance - :cost WHERE user_id = :uid AND balance >= :cost RETURNING balance`.
  Zero rows updated ⇒ insufficient credits (HTTP 402); nothing is written.
- **Idempotency** comes from the unique `idempotency_key`:
  `run:<run_id>:debit`, `run:<run_id>:refund`, `signup:<user_id>`, and a caller-supplied
  key for admin grants. Refund inserts the ledger row with `ON CONFLICT DO NOTHING` and
  updates the wallet **only if a row was inserted**, so repeated refunds are no-ops.
- The run row and its debit are created in the same transaction; a run can never exist
  without its debit, and vice versa.
- A partial unique index `agent_runs(user_id) WHERE status IN ('pending','running')`
  allows one active run per user at the database level (HTTP 409 otherwise).
- On startup, runs left `pending`/`running` by a crash are marked `failed` and refunded.
- Credits are added through the same `CreditService` (`grant`), currently exposed only via
  an admin-only endpoint and an admin CLI. A future payment webhook would call the same API.

## Alternatives considered

- **Balance computed from the ledger on every read**: correct but slower and still needs
  locking for check-then-insert; the wallet row gives a cheap lock target.
- **`SELECT ... FOR UPDATE` then update**: correct, but two round trips; the conditional
  update is simpler and equally safe.
- **Optimistic version column**: requires retry loops under contention.
- **Redis counters**: an extra datastore and a consistency boundary across systems.

## Consequences

- Concurrency correctness is verified by integration tests against real PostgreSQL
  (parallel debits against a balance of 1 yield exactly one success).
- Ledger rows are never updated or deleted by application code.
