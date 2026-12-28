# conversations Specification

## Purpose

Organises a user's interactions with an agent into conversations made of ordered messages that
persist across sessions and restarts and are visible only to their owner.

## Requirements

### Requirement: Create conversation
`POST /api/v1/conversations` with a registered `agent_id` SHALL create an empty conversation owned by
the caller and return it with 201. An unknown agent SHALL yield 404 `agent_not_found`.

#### Scenario: New Job Screening conversation
- **WHEN** a signed-in user creates a conversation with `agent_id` `job-screening`
- **THEN** the response is 201 with the conversation id, agent id, the default title "New screening" and timestamps

#### Scenario: New Prospect Generator conversation
- **WHEN** a signed-in user creates a conversation with `agent_id` `prospect-generator`, which is retired
- **THEN** the response is 404 with code `agent_not_found`

### Requirement: List conversations
`GET /api/v1/conversations` SHALL return only the caller's conversations, most recently updated first,
paginated (default 20, max 100), each with id, agent id, title and timestamps. An optional, repeatable
`exclude_agent_id` query parameter SHALL leave out the conversations of the named agents; without it the
response SHALL be unchanged. The screening sidebar uses it until the `agent-hub` change replaces that use
with its per-agent workspaces.

#### Scenario: Two users
- **WHEN** users A and B each have conversations and A lists conversations
- **THEN** only A's conversations are returned

#### Scenario: Excluding workout conversations
- **WHEN** a user with screening and workout conversations lists conversations with `exclude_agent_id=workout`
- **THEN** only the screening conversations are returned, still most recently updated first

#### Scenario: Unknown agent excluded
- **WHEN** a user lists conversations with `exclude_agent_id=does-not-exist`
- **THEN** the response is 200 with all of the user's conversations

### Requirement: Read conversation with messages
`GET /api/v1/conversations/{id}` SHALL return the conversation with all its messages in order, each with
role, parts, run id (if any) and timestamp, so that a client can re-render it exactly as it was streamed.
Another user's conversation SHALL yield 404. Conversations of retired agents SHALL remain readable.

#### Scenario: Reload after a run
- **WHEN** a user reloads a conversation in which a run succeeded
- **THEN** the messages include the user's input and the assistant message with its text and an artifact part referencing the artifact id

#### Scenario: Retired agent conversation
- **WHEN** a user reads their conversation created with `prospect-generator` before it was retired
- **THEN** the response is 200 with all its messages and artifact parts

### Requirement: Message ordering and immutability
Messages SHALL have a per-conversation sequence number that is unique and strictly increasing. Messages
SHALL NOT be edited after creation.

#### Scenario: Ordering
- **WHEN** two runs have completed in a conversation
- **THEN** its messages read user, assistant, user, assistant in sequence order

### Requirement: Conversation title
A conversation's title SHALL be set from its first input by the conversation's agent (truncated to 120
characters) and the conversation's updated time SHALL change whenever a message is added. For a
screening the title is "Screening · <first posting label>" with "(+N more)" for further postings, or
"Screening · N postings" when the first posting has no label. For a workout draft the title is
"Workout · " followed by the first line of the description, truncated to 60 characters.

#### Scenario: Title from brief
- **WHEN** the first screening has 3 postings and the first is labelled "Acme - AI Engineer"
- **THEN** the conversation title becomes "Screening · Acme - AI Engineer (+2 more)"

#### Scenario: Title without labels
- **WHEN** the first screening has 2 postings without labels
- **THEN** the conversation title becomes "Screening · 2 postings"

#### Scenario: Workout title
- **WHEN** the first workout draft's description starts with "Push day: bench 4x8, dips 3x10"
- **THEN** the conversation title becomes "Workout · Push day: bench 4x8, dips 3x10"
