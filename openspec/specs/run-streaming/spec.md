# run-streaming Specification

## Purpose

Gives the client a live, standards-based view of a run as it executes, compatible with the Vercel AI SDK
chat hook, ending in either a usable artifact reference or a clear error.

## Requirements

### Requirement: UI Message Stream response
A successful run submission SHALL respond with `text/event-stream`, header
`x-vercel-ai-ui-message-stream: v1`, caching disabled, where each event is `data: <json>` and the stream
terminates with `data: [DONE]`. The first chunk SHALL be `start` with the assistant message id.

#### Scenario: Stream framing
- **WHEN** a client submits a valid brief
- **THEN** the response headers include `x-vercel-ai-ui-message-stream: v1` and the body begins with a `start` chunk and ends with `[DONE]`

### Requirement: Run identification and progress
The stream SHALL include a `data-run` part carrying the run id and its status, updated as the run moves
through phases (`running`, `rendering`, `succeeded` or `failed`), and SHALL stream the assistant's text
incrementally (`text-start`, `text-delta`, `text-end`) while the agent is working. For a screening, a
line naming the posting and its score SHALL be streamed as soon as each posting has been analysed.

#### Scenario: Incremental text
- **WHEN** a screening of three postings runs
- **THEN** the client receives a `text-delta` for each analysed posting before the run completes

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

### Requirement: Keep-alive
While a run is executing, the stream SHALL send an SSE comment at least every 15 seconds so that proxies do
not close idle connections.

#### Scenario: Slow model
- **WHEN** the model produces no output for 40 seconds
- **THEN** the client receives at least two keep-alive comments and the stream stays open
