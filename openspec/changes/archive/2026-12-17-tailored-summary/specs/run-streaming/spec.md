## MODIFIED Requirements

### Requirement: Artifact delivery
On success the stream SHALL emit the agent's additional data parts (such as `data-screening` or
`data-summary-proposal`), then, when the run produced a document, a `data-artifact` part with the
artifact id, title and MIME type, then `finish`. The same parts SHALL be persisted in the assistant
message in the same order.

#### Scenario: Artifact in stream and history
- **WHEN** a run succeeds
- **THEN** the stream contains `data-artifact` with the artifact id and the stored assistant message contains the same part

#### Scenario: Proposal without artifact
- **WHEN** a tailor run succeeds
- **THEN** the stream contains a `data-summary-proposal` part and no `data-artifact` part, and the stored assistant message contains the same parts

### Requirement: Error delivery
On failure the stream SHALL emit an `error` chunk whose text is a user-safe message including the error
code and stating whether the credit was refunded, or that no credit was charged for a run that cost
nothing, then `finish` and `[DONE]`.

#### Scenario: Validation exhausted
- **WHEN** a run fails with `agent_output_invalid`
- **THEN** the stream contains an `error` chunk mentioning that the credit was refunded

#### Scenario: Free run fails
- **WHEN** a Create CV run fails
- **THEN** the `error` chunk says that no credit was charged and does not mention a refund
