# credit-ledger Specification

## Purpose

Tracks each user's credit balance with an immutable, auditable ledger and guarantees that
credits are granted, spent and refunded exactly once, even under concurrent requests.

## Requirements

### Requirement: Wallet and ledger consistency
Each user SHALL have exactly one wallet. Every balance change SHALL be recorded as one
immutable ledger entry (type, signed amount, resulting balance, reason, timestamp, optional
run reference, unique idempotency key) written in the same transaction as the balance change.
A wallet balance SHALL never be negative and SHALL always equal the sum of its ledger amounts.

#### Scenario: Ledger reconciles with balance
- **WHEN** any sequence of grants, debits and refunds has completed for a user
- **THEN** the wallet balance equals the sum of that user's ledger amounts and is not negative

### Requirement: Initial grant on registration
Registering a user SHALL create the wallet and a `signup_grant` ledger entry for the configured
`CREDITS_INITIAL_GRANT` (default 10) atomically with the user record.

#### Scenario: New user balance
- **WHEN** a visitor registers with default configuration
- **THEN** `GET /api/v1/auth/me` reports 10 credits and the ledger has one `signup_grant` entry of +10

### Requirement: Run debit
The system SHALL debit a run's credit cost in the same transaction that creates the run. If the
balance is lower than the cost, the debit SHALL fail with error code `insufficient_credits`
(HTTP 402 when surfaced by an endpoint) and the whole transaction SHALL be rolled back.

#### Scenario: Sufficient balance
- **WHEN** a run costing 1 is debited for a user with 3 credits
- **THEN** the balance becomes 2 and a `run_debit` entry of -1 references the run

#### Scenario: Insufficient balance
- **WHEN** a run costing 1 is debited for a user with 0 credits
- **THEN** the debit fails with `insufficient_credits`, no ledger entry or run is persisted and the balance stays 0

### Requirement: No double spending under concurrency
Concurrent debits for the same user SHALL never succeed beyond the available balance.

#### Scenario: Parallel requests on the last credit
- **WHEN** ten debits of 1 credit are attempted concurrently for a user whose balance is 1
- **THEN** exactly one succeeds, nine fail as insufficient, and the final balance is 0

### Requirement: Idempotent refunds
Refunding a run SHALL credit back exactly the amount debited for that run, at most once,
recorded as a `run_refund` ledger entry. Repeating a refund for the same run SHALL have no effect.

#### Scenario: Duplicate refund
- **WHEN** the refund for the same failed run is executed twice
- **THEN** only one `run_refund` entry exists and the balance increased once

#### Scenario: Refund of a run that was never debited
- **WHEN** a refund is requested for a run without a debit entry
- **THEN** no ledger entry is written and the balance is unchanged

### Requirement: Admin credit grants
An admin SHALL be able to grant a positive number of credits (1 to 10000) to a user identified
by email via `POST /api/v1/admin/credit-grants` with a reason and an idempotency key. Replaying
the same idempotency key SHALL return the original grant without crediting again. No other
endpoint SHALL increase a balance.

#### Scenario: Admin grants credits
- **WHEN** an admin grants 5 credits to an existing user with key `k1`
- **THEN** the response is 201, the user's balance increases by 5 and an `admin_grant` entry records the reason and admin

#### Scenario: Replayed grant
- **WHEN** the same request with key `k1` is sent again
- **THEN** the response returns the original grant and the balance does not change

#### Scenario: Unknown user
- **WHEN** an admin grants credits to an email that is not registered
- **THEN** the response is 404 and nothing is written

### Requirement: Credit visibility
`GET /api/v1/credits` SHALL return the authenticated user's balance and their ledger entries,
newest first, paginated (default 20, max 100), never including other users' entries.

#### Scenario: Viewing history
- **WHEN** a user with a signup grant and one debit requests their credits
- **THEN** the response shows the current balance and both entries, the debit first
