## MODIFIED Requirements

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

## ADDED Requirements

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
