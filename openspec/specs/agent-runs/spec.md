# agent-runs Specification

## Purpose

Defines how an agent execution is started, billed, completed, failed, refunded and recovered so that
users are charged exactly once for successful work and never for failures.

## Requirements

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

### Requirement: One active run per user
A user SHALL have at most one run in `pending` or `running` state at any time, enforced by the database.
A second submission while one is active SHALL return 409 with code `run_in_progress` and debit nothing.

#### Scenario: Double submit
- **WHEN** a user submits two briefs concurrently
- **THEN** exactly one run is created and debited, and the other request receives 409

### Requirement: Successful completion
When the agent succeeds, the system SHALL atomically mark the run `succeeded` with its structured output,
model, token usage and end time, store the artifact and its metadata when the agent produced a document,
and append the assistant message with the agent's text, its additional data parts and the artifact
reference (if any). The run SHALL complete and persist even if the client disconnected during execution.

#### Scenario: Client closes the tab mid-run
- **WHEN** the client disconnects while the agent is still running and the agent later succeeds
- **THEN** the run is `succeeded`, the artifact exists, the credit stays debited, and the conversation shows the result on reload

#### Scenario: Run without a document
- **WHEN** a tailor run succeeds
- **THEN** the run is `succeeded`, no artifact row or file exists for it, and the assistant message holds the text and the proposal part

### Requirement: Failure and refund
When the agent fails (invalid output after retries, timeout, provider error, refusal or unexpected error),
the system SHALL mark the run `failed` with an error code and a user-safe message, append an assistant
message describing the failure, and refund the run's debit exactly once.

#### Scenario: Provider error
- **WHEN** a run fails with `agent_provider_error`
- **THEN** the run is `failed`, a `run_refund` ledger entry of +1 exists, and the balance is back to its pre-run value

#### Scenario: Refund already applied
- **WHEN** failure handling runs twice for the same run
- **THEN** only one refund entry exists

### Requirement: Recovery of interrupted runs
On backend startup, every run still in `pending` or `running` state SHALL be marked `failed` with code
`run_interrupted` and refunded, and an assistant failure message SHALL be appended to its conversation.

#### Scenario: Crash during a run
- **WHEN** the backend process is killed while a run is `running` and then restarted
- **THEN** that run is `failed` with `run_interrupted`, its credit is refunded, and the user can start a new run

### Requirement: Run details
`GET /api/v1/runs/{id}` SHALL return the owner's run with status, agent id, conversation id, model, token
usage, timestamps, error code (if failed) and artifact id (if any). Other users' runs SHALL yield 404.
Internal error details and stack traces SHALL NOT be returned.

#### Scenario: Inspect a failed run
- **WHEN** the owner requests a failed run
- **THEN** the response shows status `failed` and the error code, without internal details

### Requirement: Source runs
An input MAY reference an earlier run as its source. The source SHALL belong to the same conversation
and owner (otherwise 404 `source_run_not_found`), SHALL have succeeded and SHALL be of the kind the
input expects (otherwise 422 `invalid_source_run`). These checks SHALL happen before anything is
persisted or debited.

#### Scenario: Source in another conversation
- **WHEN** a user submits an input whose source run belongs to another of their conversations
- **THEN** the response is 404 with code `source_run_not_found` and the balance is unchanged

#### Scenario: Source still running or failed
- **WHEN** a user submits an input whose source run failed
- **THEN** the response is 422 with code `invalid_source_run` and nothing is persisted

### Requirement: Zero-cost runs
A run whose computed cost is 0 SHALL start, complete and fail like any other run, without a debit or
refund ledger entry and regardless of the balance.

#### Scenario: Free run with no credits
- **WHEN** a user with 0 credits starts a run costing 0
- **THEN** the run starts, the balance stays 0 and no ledger entry references the run

#### Scenario: Free run fails
- **WHEN** a run costing 0 fails
- **THEN** the run is `failed`, no refund entry is written and the balance is unchanged
