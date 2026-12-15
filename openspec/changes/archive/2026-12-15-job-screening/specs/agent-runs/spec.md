## MODIFIED Requirements

### Requirement: Starting a run
`POST /api/v1/conversations/{id}/messages` with an input SHALL, in one transaction: validate the input
against the agent's input schema, store the user message, create a run in state `running`, and debit
the cost the agent computes for that input. Validation errors SHALL return 422 and insufficient
credits 402 (`insufficient_credits`); in both cases nothing SHALL be persisted. A conversation whose
agent is no longer registered SHALL reject new input with 404 `agent_not_found`.

#### Scenario: Run accepted
- **WHEN** a user with 10 credits submits a valid screening of 2 postings to their conversation
- **THEN** a run exists in state `running`, the balance is 9 and the response starts streaming

#### Scenario: Cost depends on the input
- **WHEN** a user with 10 credits submits a screening of 5 postings with the default configuration
- **THEN** the run's debit entry is -2 and the balance is 8

#### Scenario: No credits
- **WHEN** a user with 0 credits submits a valid input
- **THEN** the response is 402 with code `insufficient_credits`, and no message or run is created

#### Scenario: Someone else's conversation
- **WHEN** a user submits an input to a conversation owned by another user
- **THEN** the response is 404 and nothing is debited

#### Scenario: Retired agent
- **WHEN** a user submits an input to their conversation whose agent is `prospect-generator`
- **THEN** the response is 404 with code `agent_not_found` and nothing is persisted or debited
