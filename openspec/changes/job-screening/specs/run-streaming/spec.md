## MODIFIED Requirements

### Requirement: Run identification and progress
The stream SHALL include a `data-run` part carrying the run id and its status, updated as the run moves
through phases (`running`, `rendering`, `succeeded` or `failed`), and SHALL stream the assistant's text
incrementally (`text-start`, `text-delta`, `text-end`) while the agent is working. For a screening, a
line naming the posting and its score SHALL be streamed as soon as each posting has been analysed.

#### Scenario: Incremental text
- **WHEN** a screening of three postings runs
- **THEN** the client receives a `text-delta` for each analysed posting before the run completes
