## MODIFIED Requirements

### Requirement: Conversation navigation
The workspace SHALL show a sidebar listing the user's conversations (title, relative time) with a "New
screening" action, and SHALL open a conversation at a stable URL that renders its persisted messages.

#### Scenario: Revisit history
- **WHEN** the user selects a previous conversation in the sidebar
- **THEN** its inputs, assistant messages and artifact cards are displayed

### Requirement: Brief composer
The composer SHALL collect one or more postings (text and optional label) up to the agent's maximum,
with actions to add and remove postings, plus optional context; it SHALL enforce the backend's length
and count limits client-side, show the cost for the current number of postings and the current
balance, and prefill the previous input of the conversation for follow-up runs.

#### Scenario: Follow-up run
- **WHEN** a user opens the composer in a conversation that already has a screening
- **THEN** the postings and context are prefilled with that input and can be edited before resubmitting

#### Scenario: Cost follows the postings
- **WHEN** the user adds a fourth posting with the default configuration
- **THEN** the composer shows a cost of 2 credits

#### Scenario: Maximum reached
- **WHEN** the composer holds the maximum number of postings
- **THEN** the add-posting action is disabled

## ADDED Requirements

### Requirement: Retired agent conversations
A conversation whose agent is no longer registered SHALL open read-only: its messages and artifact
cards are shown and documents can be previewed, downloaded and printed, no composer is offered, and a
note explains that the agent was retired and suggests starting a new screening.

#### Scenario: Old prospect conversation
- **WHEN** the user opens a conversation created with the Prospect Generator
- **THEN** its messages and document card are shown with the retired-agent note and no composer
