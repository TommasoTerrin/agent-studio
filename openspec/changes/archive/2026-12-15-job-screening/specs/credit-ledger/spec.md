## MODIFIED Requirements

### Requirement: Admin credit grants
An admin SHALL be able to grant a positive number of credits (1 to 10000) to a user identified
by email via `POST /api/v1/admin/credit-grants` with a reason and an idempotency key. Replaying
the same idempotency key SHALL return the original grant without crediting again. Apart from
refunds, the only other endpoint that SHALL increase a balance is the self-service top-up.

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
`GET /api/v1/credits` SHALL return the authenticated user's balance, the maximum self-service top-up
per request (`topup_max`) and their ledger entries, newest first, paginated (default 20, max 100),
never including other users' entries.

#### Scenario: Viewing history
- **WHEN** a user with a signup grant and one debit requests their credits
- **THEN** the response shows the current balance, `topup_max` and both entries, the debit first

## ADDED Requirements

### Requirement: Self-service top-up
An authenticated user SHALL be able to add 1 to `CREDITS_TOPUP_MAX` (default 10) credits to their own
balance via `POST /api/v1/credits/top-ups` with an idempotency key, recorded as a `self_topup` ledger
entry in the same transaction. No payment is involved. A replayed key SHALL return the original entry
without crediting again; keys of different users never collide.

#### Scenario: Top-up
- **WHEN** a user with 0 credits tops up 10 credits with key `t1`
- **THEN** the response is 201, the balance is 10 and one `self_topup` entry of +10 exists

#### Scenario: Replayed top-up
- **WHEN** the same user sends the same request with key `t1` again
- **THEN** the response is 200 with the original entry and the balance is still 10

#### Scenario: Same key, different users
- **WHEN** users A and B each top up with key `t1`
- **THEN** both balances increase

#### Scenario: Amount above the maximum
- **WHEN** a user requests a top-up of 11 credits with the default configuration
- **THEN** the response is 422 with code `invalid_topup_amount` and nothing is written

#### Scenario: Anonymous request
- **WHEN** a request without a session posts a top-up
- **THEN** the response is 401
