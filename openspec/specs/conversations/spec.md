# conversations Specification

## Purpose

Organises a user's interactions with an agent into conversations made of ordered messages that
persist across sessions and restarts and are visible only to their owner.

## Requirements

### Requirement: Create conversation
`POST /api/v1/conversations` with a registered `agent_id` SHALL create an empty conversation owned by
the caller and return it with 201. An unknown agent SHALL yield 404 `agent_not_found`.

#### Scenario: New Prospect Generator conversation
- **WHEN** a signed-in user creates a conversation with `agent_id` `prospect-generator`
- **THEN** the response is 201 with the conversation id, agent id, a default title and timestamps

### Requirement: List conversations
`GET /api/v1/conversations` SHALL return only the caller's conversations, most recently updated first,
paginated (default 20, max 100), each with id, agent id, title and timestamps.

#### Scenario: Two users
- **WHEN** users A and B each have conversations and A lists conversations
- **THEN** only A's conversations are returned

### Requirement: Read conversation with messages
`GET /api/v1/conversations/{id}` SHALL return the conversation with all its messages in order, each with
role, parts, run id (if any) and timestamp, so that a client can re-render it exactly as it was streamed.
Another user's conversation SHALL yield 404.

#### Scenario: Reload after a run
- **WHEN** a user reloads a conversation in which a run succeeded
- **THEN** the messages include the user's brief and the assistant message with its text and an artifact part referencing the artifact id

### Requirement: Message ordering and immutability
Messages SHALL have a per-conversation sequence number that is unique and strictly increasing. Messages
SHALL NOT be edited after creation.

#### Scenario: Ordering
- **WHEN** two runs have completed in a conversation
- **THEN** its messages read user, assistant, user, assistant in sequence order

### Requirement: Conversation title
A conversation's title SHALL be set from its first brief as "<role title> · <company name>" (truncated to
120 characters) and the conversation's updated time SHALL change whenever a message is added.

#### Scenario: Title from brief
- **WHEN** the first brief has role "AI Engineer" and company "Acme"
- **THEN** the conversation title becomes "AI Engineer · Acme"
