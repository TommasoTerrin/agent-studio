# Spec Delta

## MODIFIED Requirements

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
