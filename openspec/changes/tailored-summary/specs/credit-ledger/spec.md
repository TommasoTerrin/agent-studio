## MODIFIED Requirements

### Requirement: Run debit
The system SHALL debit a run's credit cost in the same transaction that creates the run. If the
balance is lower than the cost, the debit SHALL fail with error code `insufficient_credits`
(HTTP 402 when surfaced by an endpoint) and the whole transaction SHALL be rolled back. A cost of 0
SHALL write no ledger entry and leave the balance unchanged.

#### Scenario: Sufficient balance
- **WHEN** a run costing 1 is debited for a user with 3 credits
- **THEN** the balance becomes 2 and a `run_debit` entry of -1 references the run

#### Scenario: Insufficient balance
- **WHEN** a run costing 1 is debited for a user with 0 credits
- **THEN** the debit fails with `insufficient_credits`, no ledger entry or run is persisted and the balance stays 0

#### Scenario: Zero cost
- **WHEN** a run costing 0 is debited for a user with 0 credits
- **THEN** no ledger entry is written, the balance stays 0 and a later refund of that run writes nothing
