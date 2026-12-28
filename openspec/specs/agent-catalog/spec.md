# agent-catalog Specification

## Purpose

Lets the platform and its users discover which agents exist, what they do and what they cost,
so new agents can be added without changing authentication, credits or storage.

## Requirements

### Requirement: Agent listing
`GET /api/v1/agents` SHALL return, for authenticated users, every registered agent with its id,
display name, description, credit cost per unit, unit size (how many inputs one unit covers; 1 for a
flat price per run), the fixed cost of each additional action it supports and the input fields it
expects.

#### Scenario: Job Screening listed
- **WHEN** a signed-in user calls `GET /api/v1/agents`
- **THEN** the response includes `job-screening` with credit cost equal to `CREDITS_SCREENING_GROUP_COST`, unit size 3, action costs `tailor` equal to `CREDITS_TAILOR_COST` and `render_cv` equal to 0, and an input schema whose screening variant's `postings` list has at most `SCREENING_MAX_POSTINGS` items

#### Scenario: Workout listed
- **WHEN** a signed-in user calls `GET /api/v1/agents`
- **THEN** the response includes `workout` with credit cost equal to `CREDITS_WORKOUT_DRAFT_COST`, unit size 1, no additional actions, and an input schema whose description is limited to 4000 characters

#### Scenario: Prospect Generator listed
- **WHEN** a signed-in user calls `GET /api/v1/agents` after the Prospect Generator was retired
- **THEN** the response does not include `prospect-generator`

#### Scenario: Anonymous request
- **WHEN** a request without a session calls `GET /api/v1/agents`
- **THEN** the response is 401

### Requirement: Unknown agents are rejected
Any operation referencing an agent id that is not registered SHALL fail with 404 and code `agent_not_found`.

#### Scenario: Unknown id
- **WHEN** a client references agent id `does-not-exist`
- **THEN** the response is 404 with code `agent_not_found`

### Requirement: Agents are added by registration only
Adding an agent SHALL require only a new agent package and its registration; authentication,
credit, conversation, run and artifact behavior SHALL apply to it without modification.

#### Scenario: Test agent registered
- **WHEN** a test registers an additional minimal agent
- **THEN** it appears in `GET /api/v1/agents` with its own cost and no other module was changed
